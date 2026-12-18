# -*- coding: utf-8 -*-
import base64
import json
import logging
import re
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

import requests
from odoo import http
from odoo.exceptions import UserError, ValidationError
from odoo.http import request
from odoo.tools.mimetypes import guess_mimetype

_logger = logging.getLogger(__name__)

CORS_HEADERS = [
    ('Access-Control-Allow-Origin', '*'),
    ('Access-Control-Allow-Methods', 'GET, POST, OPTIONS'),
    ('Access-Control-Allow-Headers', 'Content-Type, Authorization, X-Requested-With'),
]

KONNECT_API_URLS = {
    'sandbox': 'https://api.sandbox.konnect.network/api/v2',
    'production': 'https://api.konnect.network/api/v2',
}


class KonnectIntegrationError(Exception):
    pass


def _json_response(data, status=200):
    headers = [('Content-Type', 'application/json; charset=utf-8')] + CORS_HEADERS
    return request.make_response(
        json.dumps(data, ensure_ascii=False, default=str),
        headers=headers,
        status=status,
    )


def _error_response(message, status=400):
    return _json_response({'success': False, 'error': message}, status=status)


def _is_admin_session():
    uid = request.session.uid
    return bool(
        uid
        and request.env.user.id == uid
        and request.env.user.has_group('base.group_system')
    )


def _get_konnect_configuration(env):
    params = env['ir.config_parameter'].sudo()
    api_key = params.get_str('boutique_en_ligne.konnect_api_key')
    wallet_id = params.get_str('boutique_en_ligne.konnect_receiver_wallet_id')
    environment = params.get_str('boutique_en_ligne.konnect_environment', 'sandbox')
    api_url = KONNECT_API_URLS.get(environment)
    if not api_key or not wallet_id or not api_url:
        raise UserError(
            "La passerelle Konnect n'est pas configurée. "
            "Un administrateur doit renseigner les paramètres Konnect dans Odoo."
        )
    return api_url, api_key, wallet_id


def _konnect_request(env, method, endpoint, payload=None):
    api_url, api_key, _wallet_id = _get_konnect_configuration(env)
    try:
        response = requests.request(
            method,
            '%s/%s' % (api_url, endpoint.lstrip('/')),
            headers={'x-api-key': api_key},
            json=payload,
            timeout=(5, 20),
        )
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as err:
        _logger.warning("Échec de communication avec Konnect: %s", err)
        raise KonnectIntegrationError("Impossible de joindre la passerelle Konnect.") from err
    except ValueError as err:
        raise KonnectIntegrationError("Konnect a retourné une réponse invalide.") from err
    if not isinstance(data, dict):
        raise KonnectIntegrationError("Konnect a retourné une réponse invalide.")
    return data


def _amount_to_millimes(value):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise UserError("Le montant de l'avance est invalide.")
    if not amount.is_finite() or amount <= 0:
        raise UserError("Le montant de l'avance doit être supérieur à zéro.")
    millimes = amount * 1000
    if millimes != millimes.to_integral_value():
        raise UserError("Le montant de l'avance ne peut pas dépasser trois décimales.")
    return int(millimes)


def _decode_odoo_image(raw_value):
    """Decode an Odoo binary/Image field (base64 str/bytes or data URI) into raw bytes."""
    if not raw_value:
        return b''
    if isinstance(raw_value, bytes):
        raw_str = raw_value.decode('ascii', errors='ignore')
    else:
        raw_str = str(raw_value)
    if raw_str.startswith('data:') and ';base64,' in raw_str:
        raw_str = raw_str.split(';base64,', 1)[1]
    try:
        return base64.b64decode(raw_str)
    except Exception:
        return b''


def _detect_image_mimetype(image_bytes):
    """Detect the exact MIME type for all common web & desktop image formats."""
    if not image_bytes:
        return 'application/octet-stream'
    head = image_bytes[:64]
    stripped = image_bytes.lstrip()[:256].lower()
    if head.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if head.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if head.startswith((b'GIF87a', b'GIF89a')):
        return 'image/gif'
    if len(head) >= 12 and head[:4] == b'RIFF' and head[8:12] == b'WEBP':
        return 'image/webp'
    if stripped.startswith(b'<svg') or (stripped.startswith(b'<?xml') and b'<svg' in stripped):
        return 'image/svg+xml'
    if len(head) >= 12 and head[4:8] == b'ftyp':
        brand = head[8:12].lower()
        if brand in (b'avif', b'avis'):
            return 'image/avif'
        if brand in (b'heic', b'heix', b'hevc', b'hevx', b'mif1', b'msf1'):
            return 'image/heic'
    if head.startswith(b'BM'):
        return 'image/bmp'
    if head.startswith((b'\x00\x00\x01\x00', b'\x00\x00\x02\x00')):
        return 'image/x-icon'
    if head.startswith((b'II*\x00', b'MM\x00*')):
        return 'image/tiff'
    mime = guess_mimetype(image_bytes)
    if mime and mime.startswith('image/'):
        return mime
    return 'image/png'


def _serialize_produit(prod):
    has_img = bool(prod.image_1920 or prod.image_128)
    version = int(prod.write_date.timestamp()) if prod.write_date else 0
    return {
        'id': prod.id,
        'name': prod.name,
        'reference': prod.reference,
        'description': prod.description or '',
        'prix_unitaire': round(prod.prix_unitaire, 3),
        'stock': prod.stock,
        'seuil_alerte': prod.seuil_alerte,
        'etat_stock': prod.etat_stock,
        'quantite_vendue': prod.quantite_vendue,
        'categorie': {
            'id': prod.categorie_id.id,
            'name': prod.categorie_id.name,
        } if prod.categorie_id else None,
        'etiquettes': [
            {'id': tag.id, 'name': tag.name, 'color': tag.color}
            for tag in prod.etiquette_ids
        ],
        'has_image': has_img,
        'image_url': '/api/boutique/produits/%d/image?v=%d' % (prod.id, version) if has_img else None,
    }


def _serialize_commande(cmd):
    return {
        'id': cmd.id,
        'name': cmd.name,
        'code_suivi': cmd.code_suivi or '',
        'state': cmd.state,
        'date_commande': cmd.date_commande.isoformat() if cmd.date_commande else None,
        'date_paiement': cmd.date_paiement.isoformat() if cmd.date_paiement else None,
        'mode_paiement': cmd.mode_paiement,
        'mode_paiement_solde': cmd.mode_paiement_solde or '',
        'mode_paiement_solde_details': cmd.mode_paiement_solde_details or '',
        'montant_avance_demande': round(cmd.montant_avance_demande, 3),
        'montant_avance_paye': round(cmd.montant_avance_paye, 3),
        'montant_solde_paye': round(cmd.montant_solde_paye, 3),
        'montant_paye': round(cmd.montant_paye, 3),
        'montant_restant': round(cmd.montant_restant, 3),
        'montant_solde_prevu': round(cmd.montant_solde_prevu, 3),
        'etat_paiement_avance': cmd.etat_paiement_avance,
        'note': cmd.note or '',
        'taux_tva': cmd.taux_tva,
        'montant_ht': round(cmd.montant_ht, 3),
        'montant_tva': round(cmd.montant_tva, 3),
        'montant_ttc': round(cmd.montant_ttc, 3),
        'nb_articles': cmd.nb_articles,
        'client': {
            'id': cmd.client_id.id,
            'name': cmd.client_id.name,
            'email': cmd.client_id.email or '',
            'phone': cmd.client_id.phone or '',
            'city': cmd.client_id.city or '',
        } if cmd.client_id else None,
        'lignes': [
            {
                'id': l.id,
                'produit_id': l.produit_id.id,
                'produit_name': l.produit_id.name,
                'produit_reference': l.produit_id.reference,
                'quantite': l.quantite,
                'prix_unitaire': round(l.prix_unitaire, 3),
                'remise': l.remise,
                'sous_total': round(l.sous_total, 3),
            }
            for l in cmd.ligne_ids
        ],
    }


def _verifier_paiement_konnect(env, cmd, payment_ref):
    if cmd.konnect_payment_ref != payment_ref:
        raise UserError("La référence Konnect ne correspond pas à cette commande.")
    if cmd.etat_paiement_avance == 'paye':
        return 'success'

    response_data = _konnect_request(
        env,
        'GET',
        'payments/%s' % quote(payment_ref, safe=''),
    )
    payment = response_data.get('payment')
    if not isinstance(payment, dict):
        raise KonnectIntegrationError("Réponse de vérification Konnect invalide.")

    try:
        expected_amount = _amount_to_millimes(cmd.montant_avance_demande)
        provider_amount = int(Decimal(str(payment.get('amount'))))
    except (UserError, InvalidOperation, TypeError, ValueError, OverflowError) as err:
        raise UserError("Montant de paiement Konnect invalide.") from err

    if (
        payment.get('id') != payment_ref
        or payment.get('orderId') != cmd.code_suivi
        or str(payment.get('token', '')).upper() != 'TND'
        or provider_amount != expected_amount
    ):
        _logger.warning("Les données du paiement Konnect ne correspondent pas à la commande %s.", cmd.id)
        raise UserError("Les données du paiement ne correspondent pas à la commande.")

    payment_status = str(payment.get('status', '')).lower()
    if payment_status == 'completed':
        try:
            reached_amount = int(Decimal(str(payment.get('reachedAmount'))))
        except (InvalidOperation, TypeError, ValueError, OverflowError) as err:
            raise UserError("Montant reçu par Konnect invalide.") from err
        if reached_amount < expected_amount:
            raise UserError("Le montant reçu ne couvre pas l'avance demandée.")
        cmd._confirmer_avance_konnect(payment_ref, expected_amount / 1000.0)
        return 'success'

    if payment_status in ('failed', 'expired', 'cancelled', 'canceled'):
        cmd.write({'etat_paiement_avance': 'echoue'})
        return 'failed'
    return 'pending'


class BoutiqueApiController(http.Controller):
    """API REST/JSON pour connecter l'application web externe à Odoo 20."""

    @http.route(
        [
            '/api/boutique/health',
            '/api/boutique/dashboard',
            '/api/boutique/categories',
            '/api/boutique/etiquettes',
            '/api/boutique/produits',
            '/api/boutique/produits/<int:prod_id>',
            '/api/boutique/commandes',
            '/api/boutique/commandes/<string:ref_or_id>',
            '/api/boutique/commandes/<int:cmd_id>/action',
            '/api/boutique/commandes/<int:cmd_id>/pdf',
            '/api/boutique/chatbot',
        ],
        type='http',
        auth='none',
        methods=['OPTIONS'],
        csrf=False,
        sitemap=False,
    )
    def api_options(self, **kw):
        return request.make_response('', headers=CORS_HEADERS, status=204)

    @http.route('/api/boutique/health', type='http', auth='none', methods=['GET'], csrf=False, sitemap=False)
    def api_health(self, **kw):
        return _json_response({
            'success': True,
            'status': 'ok',
            'module': 'boutique_en_ligne',
            'odoo_version': '20.0',
            'db': request.db,
        })

    @http.route('/api/boutique/dashboard', type='http', auth='none', methods=['GET'], csrf=False, sitemap=False)
    def api_dashboard(self, **kw):
        """Retourne les indicateurs et statistiques temps réel pour le tableau de bord."""
        env = request.env
        Produit = env['boutique.produit'].sudo()
        Categorie = env['boutique.categorie'].sudo()
        Commande = env['boutique.commande'].sudo()
        Client = env['boutique.client'].sudo()

        produits = Produit.search([('active', '=', True)])
        categories = Categorie.search([], order='name asc')
        all_cmds = Commande.search([], order='date_commande desc, id desc')
        cmds_confirmes = all_cmds.filtered(lambda c: c.state in ('valide', 'paye', 'livre'))

        ca_total = sum(cmds_confirmes.mapped('montant_ttc'))
        nb_confirmes = len(cmds_confirmes)
        panier_moyen = (ca_total / nb_confirmes) if nb_confirmes else 0.0

        states_count = {
            state_key: len(all_cmds.filtered(lambda c, k=state_key: c.state == k))
            for state_key in ('panier', 'valide', 'paye', 'livre', 'annule')
        }

        cat_stats = []
        for cat in categories:
            cat_prods = produits.filtered(lambda p, cid=cat.id: p.categorie_id.id == cid)
            cat_lignes = cmds_confirmes.mapped('ligne_ids').filtered(lambda l, cid=cat.id: l.produit_id.categorie_id.id == cid)
            cat_ca = sum(cat_lignes.mapped('sous_total')) * 1.19
            cat_stats.append({
                'id': cat.id,
                'name': cat.name,
                'nb_produits': len(cat_prods),
                'stock_total': sum(cat_prods.mapped('stock')),
                'ca_ttc': round(cat_ca, 3),
            })

        top_produits = [
            {
                'id': p.id,
                'name': p.name,
                'reference': p.reference,
                'prix_unitaire': round(p.prix_unitaire, 3),
                'stock': p.stock,
                'etat_stock': p.etat_stock,
                'quantite_vendue': p.quantite_vendue,
                'ca_estime': round(p.quantite_vendue * p.prix_unitaire * 1.19, 3),
            }
            for p in produits.sorted(key=lambda p: (p.quantite_vendue, p.stock), reverse=True)[:5]
        ]

        alertes_stock = [
            {
                'id': p.id,
                'name': p.name,
                'reference': p.reference,
                'stock': p.stock,
                'seuil_alerte': p.seuil_alerte,
                'etat_stock': p.etat_stock,
            }
            for p in produits.filtered(lambda p: p.etat_stock in ('rupture', 'faible')).sorted(key=lambda p: p.stock)[:6]
        ]

        recent_commandes = [
            {
                'id': c.id,
                'name': c.name,
                'code_suivi': c.code_suivi or '',
                'state': c.state,
                'client_name': c.client_id.name if c.client_id else '',
                'montant_ttc': round(c.montant_ttc, 3),
                'nb_articles': c.nb_articles,
                'date_commande': c.date_commande.isoformat() if c.date_commande else None,
            }
            for c in all_cmds[:5]
        ]

        return _json_response({
            'success': True,
            'kpis': {
                'ca_total_ttc': round(ca_total, 3),
                'nb_commandes': nb_confirmes,
                'nb_commandes_total': len(all_cmds),
                'panier_moyen_ttc': round(panier_moyen, 3),
                'nb_produits': len(produits),
                'nb_disponible': len(produits.filtered(lambda p: p.etat_stock == 'disponible')),
                'nb_faible': len(produits.filtered(lambda p: p.etat_stock == 'faible')),
                'nb_rupture': len(produits.filtered(lambda p: p.etat_stock == 'rupture')),
                'nb_clients': Client.search_count([]),
                'nb_categories': len(categories),
            },
            'states': states_count,
            'categories': cat_stats,
            'top_produits': top_produits,
            'alertes_stock': alertes_stock,
            'recent_commandes': recent_commandes,
        })

    @http.route('/api/boutique/categories', type='http', auth='none', methods=['GET'], csrf=False, sitemap=False)
    def api_categories(self, **kw):
        categories = request.env['boutique.categorie'].sudo().search([], order='name asc')
        return _json_response({
            'success': True,
            'count': len(categories),
            'categories': [
                {
                    'id': cat.id,
                    'name': cat.name,
                    'description': cat.description or '',
                    'nb_produits': cat.nb_produits,
                }
                for cat in categories
            ],
        })

    @http.route('/api/boutique/etiquettes', type='http', auth='none', methods=['GET'], csrf=False, sitemap=False)
    def api_etiquettes(self, **kw):
        tags = request.env['boutique.etiquette'].sudo().search([], order='name asc')
        return _json_response({
            'success': True,
            'count': len(tags),
            'etiquettes': [
                {'id': tag.id, 'name': tag.name, 'color': tag.color}
                for tag in tags
            ],
        })

    @http.route('/api/boutique/produits', type='http', auth='none', methods=['GET'], csrf=False, sitemap=False)
    def api_produits(self, categorie_id=None, search=None, etat_stock=None, sort=None, **kw):
        domain = [('active', '=', True)]
        if categorie_id:
            try:
                domain.append(('categorie_id', '=', int(categorie_id)))
            except ValueError:
                return _error_response("Le paramètre categorie_id doit être un entier.")
        if etat_stock in ('disponible', 'faible', 'rupture'):
            domain.append(('etat_stock', '=', etat_stock))
        if search:
            term = search.strip()
            if term:
                domain += ['|', '|', ('name', 'ilike', term), ('reference', 'ilike', term), ('description', 'ilike', term)]

        order_map = {
            'prix_asc': 'prix_unitaire asc, name asc',
            'prix_desc': 'prix_unitaire desc, name asc',
            'name': 'name asc',
            'newest': 'id desc',
        }
        order = order_map.get(sort, 'name asc')
        produits = request.env['boutique.produit'].sudo().search(domain, order=order)
        return _json_response({
            'success': True,
            'count': len(produits),
            'produits': [_serialize_produit(p) for p in produits],
        })

    @http.route('/api/boutique/produits/<int:prod_id>', type='http', auth='none', methods=['GET'], csrf=False, sitemap=False)
    def api_produit_detail(self, prod_id, **kw):
        prod = request.env['boutique.produit'].sudo().browse(prod_id)
        if not prod.exists():
            return _error_response('Produit introuvable.', status=404)
        return _json_response({'success': True, 'produit': _serialize_produit(prod)})

    @http.route('/api/boutique/produits/<int:prod_id>/image', type='http', auth='none', methods=['GET'], csrf=False, sitemap=False)
    def api_produit_image(self, prod_id, size=None, **kw):
        prod = request.env['boutique.produit'].sudo().browse(prod_id)
        if not prod.exists():
            return request.not_found()

        field_order = ('image_128', 'image_1920') if str(size) == '128' else ('image_1920', 'image_128')
        image_bytes = b''
        mimetype = None
        IrBinary = request.env['ir.binary'].sudo()

        for field_name in field_order:
            val = prod[field_name]
            if not val:
                continue
            try:
                stream = IrBinary._record_to_stream(prod, field_name)
                data = stream.read()
                if isinstance(data, (bytes, bytearray)) and data:
                    image_bytes = bytes(data)
                    smime = getattr(stream, 'mimetype', None)
                    if smime and smime.startswith('image/'):
                        mimetype = smime
                    break
            except Exception as exc:
                _logger.debug("ir.binary stream fallback for %s.%s: %s", prod.id, field_name, exc)
            if hasattr(val, 'content') and val.content:
                image_bytes = bytes(val.content)
                break

        if not image_bytes:
            return request.not_found()

        detected = _detect_image_mimetype(image_bytes)
        if not mimetype or mimetype == 'application/octet-stream':
            mimetype = detected

        return request.make_response(
            image_bytes,
            headers=[
                ('Content-Type', mimetype),
                ('X-Content-Type-Options', 'nosniff'),
                ('Cache-Control', 'public, max-age=3600'),
            ] + CORS_HEADERS,
        )

    @http.route(
        '/api/boutique/commandes',
        type='http',
        auth='none',
        methods=['POST'],
        csrf=False,
        sitemap=False,
        readonly=False,
    )
    def api_create_commande(self, **kw):
        try:
            payload = json.loads(request.httprequest.data.decode('utf-8') or '{}')
        except (ValueError, UnicodeDecodeError):
            return _error_response('Corps JSON invalide.')

        client_data = payload.get('client') or {}
        lignes_data = payload.get('lignes') or []
        if not (client_data.get('name') or '').strip():
            return _error_response('Le nom du client est obligatoire.')
        if not (client_data.get('email') or '').strip():
            return _error_response("L'email du client est obligatoire.")
        if not (client_data.get('phone') or '').strip():
            return _error_response('Le téléphone du client est obligatoire.')
        if not (client_data.get('city') or '').strip():
            return _error_response('La ville du client est obligatoire.')
        if not (client_data.get('street') or '').strip():
            return _error_response("L'adresse de livraison est obligatoire.")
        if not (payload.get('note') or '').strip():
            return _error_response('Les instructions de livraison sont obligatoires.')
        if not lignes_data:
            return _error_response('La commande doit contenir au moins un produit.')

        try:
            avance_millimes = _amount_to_millimes(payload.get('montant_avance'))
        except UserError as err:
            return _error_response(str(err))

        mode_paiement_solde = payload.get('mode_paiement_solde')
        modes_solde_acceptes = ('virement', 'especes', 'carte_tpe', 'autre')
        if mode_paiement_solde not in modes_solde_acceptes:
            return _error_response("Veuillez choisir un mode de paiement valide pour le solde.")
        details_solde = (payload.get('mode_paiement_solde_details') or '').strip()
        if mode_paiement_solde == 'autre' and not details_solde:
            return _error_response("Veuillez préciser le mode de paiement du solde.")

        env = request.env
        Client = env['boutique.client'].sudo()
        Partner = env['res.partner'].sudo()
        Commande = env['boutique.commande'].sudo()
        Ligne = env['boutique.commande.ligne'].sudo()

        try:
            with env.cr.savepoint():
                email = (client_data.get('email') or '').strip()
                client = Client.search([('email', '=', email)], limit=1) if email else Client.browse()
                if not client:
                    partner_vals = {
                        'name': client_data['name'].strip(),
                        'email': email or False,
                        'phone': (client_data.get('phone') or '').strip() or False,
                        'city': (client_data.get('city') or '').strip() or False,
                        'street': (client_data.get('street') or '').strip() or False,
                    }
                    partner = Partner.create(partner_vals)
                    client = Client.create({'partner_id': partner.id})
                else:
                    update_vals = {}
                    for field in ('phone', 'city', 'street'):
                        val = (client_data.get(field) or '').strip()
                        if val:
                            update_vals[field] = val
                    if update_vals:
                        client.partner_id.write(update_vals)

                cmd = Commande.create({
                    'client_id': client.id,
                    'mode_paiement': 'manuel',
                    'mode_paiement_solde': mode_paiement_solde,
                    'mode_paiement_solde_details': details_solde or False,
                    'note': (payload.get('note') or '').strip() or False,
                })

                for item in lignes_data:
                    prod_id = int(item.get('produit_id', 0))
                    quantite = int(item.get('quantite', 1))
                    remise = float(item.get('remise', 0.0))
                    Ligne.create({
                        'commande_id': cmd.id,
                        'produit_id': prod_id,
                        'quantite': quantite,
                        'remise': remise,
                    })

                montant_total_millimes = int(round(Decimal(str(cmd.montant_ttc)) * 1000))
                if avance_millimes > montant_total_millimes:
                    raise UserError("L'avance ne peut pas dépasser le montant total de la commande.")

                cmd.write({
                    'montant_avance_demande': avance_millimes / 1000.0,
                    'etat_paiement_avance': 'en_attente',
                })
                cmd.action_valider()

                return _json_response({
                    'success': True,
                    'message': (
                        "Commande enregistrée. Un administrateur vous contactera pour "
                        "organiser le règlement de l'avance et la confirmer."
                    ),
                    'commande': _serialize_commande(cmd),
                }, status=201)
        except (UserError, ValidationError) as err:
            return _error_response(str(err), status=400)
        except KonnectIntegrationError as err:
            return _error_response(str(err), status=502)
        except Exception as err:
            _logger.exception("Erreur API création commande")
            return _error_response("Erreur lors de la création de la commande.", status=500)

    @http.route('/api/boutique/commandes/<string:ref_or_id>', type='http', auth='none', methods=['GET'], csrf=False, sitemap=False)
    def api_get_commande(self, ref_or_id, **kw):
        Commande = request.env['boutique.commande'].sudo()
        term = ref_or_id.strip()
        if term.isdigit():
            cmd = Commande.browse(int(term))
        else:
            cmd = Commande.search([
                '|',
                ('code_suivi', '=ilike', term),
                ('name', '=ilike', term),
            ], limit=1)
        if not cmd.exists():
            return _error_response('Commande introuvable.', status=404)
        return _json_response({'success': True, 'commande': _serialize_commande(cmd)})

    @http.route(
        '/api/boutique/paiements/konnect/webhook',
        type='http',
        auth='public',
        methods=['GET'],
        csrf=False,
        sitemap=False,
    )
    def api_konnect_webhook(self, payment_ref=None, **kw):
        payment_ref = (payment_ref or '').strip()
        if not payment_ref or len(payment_ref) > 128:
            return _error_response("Référence de paiement Konnect manquante ou invalide.")

        Commande = request.env['boutique.commande'].sudo()
        cmd = Commande.search([('konnect_payment_ref', '=', payment_ref)], limit=1)
        if not cmd:
            return _error_response('Paiement Konnect introuvable.', status=404)

        try:
            result = _verifier_paiement_konnect(request.env, cmd, payment_ref)
        except (UserError, KonnectIntegrationError) as err:
            _logger.warning("Impossible de vérifier le paiement Konnect de la commande %s.", cmd.id)
            return _error_response(str(err), status=502)

        return _json_response({'success': True, 'payment_status': result})

    @http.route(
        '/api/boutique/paiements/konnect/return',
        type='http',
        auth='public',
        methods=['GET'],
        csrf=False,
        sitemap=False,
    )
    def api_konnect_return(self, code=None, **kw):
        code = (code or '').strip()
        cmd = request.env['boutique.commande'].sudo().search(
            [('code_suivi', '=', code)],
            limit=1,
        )
        if not cmd or not cmd.konnect_payment_ref:
            return request.redirect('/boutique?payment=pending')

        try:
            result = _verifier_paiement_konnect(
                request.env,
                cmd,
                cmd.konnect_payment_ref,
            )
        except (UserError, KonnectIntegrationError):
            _logger.warning("Impossible de vérifier le retour Konnect de la commande %s.", cmd.id)
            result = 'pending'

        return request.redirect(
            '/boutique?payment=%s&code=%s' % (result, quote(cmd.code_suivi, safe=''))
        )

    @http.route(
        '/api/boutique/commandes/<int:cmd_id>/action',
        type='http',
        auth='none',
        methods=['POST'],
        csrf=False,
        sitemap=False,
        readonly=False,
    )
    def api_commande_action(self, cmd_id, **kw):
        if not _is_admin_session():
            return _error_response(
                "La gestion des commandes est réservée à l'administrateur.",
                status=403,
            )

        try:
            payload = json.loads(request.httprequest.data.decode('utf-8') or '{}')
        except (ValueError, UnicodeDecodeError):
            return _error_response('Corps JSON invalide.')

        action_name = payload.get('action')
        actions_map = {
            'valider': 'action_valider',
            'confirmer_avance': 'action_confirmer_avance_manuellement',
            'payer': 'action_payer',
            'livrer': 'action_livrer',
            'annuler': 'action_annuler',
            'remettre_panier': 'action_remettre_panier',
        }
        method_name = actions_map.get(action_name)
        if not method_name:
            return _error_response("Action invalide. Actions possibles : %s" % ', '.join(actions_map.keys()))

        cmd = request.env['boutique.commande'].sudo().browse(cmd_id)
        if not cmd.exists():
            return _error_response('Commande introuvable.', status=404)

        try:
            with request.env.cr.savepoint():
                getattr(cmd, method_name)()
                return _json_response({
                    'success': True,
                    'commande': _serialize_commande(cmd),
                })
        except (UserError, ValidationError) as err:
            return _error_response(str(err), status=400)

    @http.route('/api/boutique/commandes/<int:cmd_id>/pdf', type='http', auth='none', methods=['GET'], csrf=False, sitemap=False)
    def api_commande_pdf(self, cmd_id, **kw):
        """Génère et retourne le rapport PDF QWeb officiel Odoo pour une commande."""
        cmd = request.env['boutique.commande'].sudo().browse(cmd_id)
        if not cmd.exists():
            return _error_response('Commande introuvable.', status=404)
        try:
            pdf_bytes, _ = request.env['ir.actions.report'].sudo()._render_qweb_pdf(
                'boutique_en_ligne.action_report_boutique_commande', [cmd.id]
            )
            safe_ref = re.sub(r'[^A-Za-z0-9_-]+', '_', cmd.name or f'CMD_{cmd.id}')
            return request.make_response(
                pdf_bytes,
                headers=[
                    ('Content-Type', 'application/pdf'),
                    ('Content-Disposition', f'attachment; filename="Commande_{safe_ref}.pdf"'),
                ] + CORS_HEADERS,
            )
        except Exception as err:
            _logger.exception("Erreur génération PDF commande %s", cmd_id)
            return _error_response("Erreur génération PDF : %s" % err, status=500)

    @http.route('/api/boutique/chatbot', type='http', auth='none', methods=['POST'], csrf=False, sitemap=False)
    def api_chatbot(self, **kw):
        """Assistant Chatbot intelligent connecté en direct aux modèles Odoo."""
        try:
            payload = json.loads(request.httprequest.data.decode('utf-8') or '{}')
        except (ValueError, UnicodeDecodeError):
            return _error_response('Corps JSON invalide.')

        raw_msg = (payload.get('message') or '').strip()
        if not raw_msg:
            return _error_response('Le message est vide.')

        msg = raw_msg.lower()
        env = request.env
        Produit = env['boutique.produit'].sudo()
        Categorie = env['boutique.categorie'].sudo()
        Commande = env['boutique.commande'].sudo()
        Client = env['boutique.client'].sudo()

        default_suggestions = [
            'Offres budget < 300 TND',
            'Offres budget < 1000 TND',
            'Produits disponibles',
            'Stock faible / Rupture',
            'Résumé boutique',
        ]

        # 1. Suivi d'une commande par référence (CMD/... ou TRK-...)
        cmd_match = re.search(r'(trk-[0-9]{4}-[0-9]+|cmd/[0-9]{4}/[0-9]+)', msg, re.IGNORECASE)
        if cmd_match:
            ref = cmd_match.group(1)
            cmd = Commande.search([
                '|',
                ('code_suivi', '=ilike', ref),
                ('name', '=ilike', ref),
            ], limit=1)
            if cmd:
                state_labels = {
                    'panier': 'Panier',
                    'valide': 'Validée',
                    'paye': 'Payée',
                    'livre': 'Livrée',
                    'annule': 'Annulée',
                }
                reply = (
                    "📦 Commande %s\n"
                    "• Statut : %s\n"
                    "• Client : %s\n"
                    "• Articles : %d\n"
                    "• Total TTC : %.3f TND"
                ) % (cmd.name, state_labels.get(cmd.state, cmd.state), cmd.client_id.name, cmd.nb_articles, cmd.montant_ttc)
                return _json_response({
                    'success': True,
                    'reply': reply,
                    'commande': _serialize_commande(cmd),
                    'produits': [],
                    'suggestions': default_suggestions,
                })
            return _json_response({
                'success': True,
                'reply': "Je n'ai trouvé aucune commande portant le numéro %s." % ref.upper(),
                'commande': None,
                'produits': [],
                'suggestions': default_suggestions,
            })

        # 2. Salutations / Aide
        if any(w in msg for w in ('bonjour', 'salut', 'bonsoir', 'hello', 'coucou', 'aide', 'help')):
            nb_prod = Produit.search_count([('active', '=', True)])
            nb_cat = Categorie.search_count([])
            reply = (
                "Bonjour ! 👋 Je suis l'assistant virtuel de la Boutique en Ligne (connecté à Odoo 20).\n"
                "Actuellement, nous avons %d produit(s) répartis dans %d catégorie(s).\n\n"
                "Vous pouvez me demander :\n"
                "• Des offres selon votre budget (ex: « mon budget est 500 TND » ou « entre 100 et 400 DT »)\n"
                "• Le prix ou la disponibilité d'un produit (ex: « smartphone »)\n"
                "• Les alertes de stock ou ruptures\n"
                "• Le suivi d'une commande (ex: « CMD/2026/00001 »)\n"
                "• Un résumé des ventes et statistiques"
            ) % (nb_prod, nb_cat)
            return _json_response({
                'success': True,
                'reply': reply,
                'produits': [],
                'commande': None,
                'suggestions': default_suggestions,
            })

        # 2b. Recommandations d'offres selon le budget monétaire du client
        range_match = re.search(
            r'entre\s+(\d+(?:[.,]\d+)?)\s*(?:tnd|dt|dinars?)?\s+et\s+(\d+(?:[.,]\d+)?)',
            msg,
        )
        budget_keywords = (
            'budget', 'offre', 'offres', 'moins de', 'max', 'maximum',
            'jusqu', 'tnd', 'dt', 'dinar', 'dinars', '<', '<=', 'pour ', 'avec ',
        )
        num_match = re.search(r'(\d+(?:[.,]\d+)?)', msg)
        is_pure_number = bool(re.fullmatch(r'\s*\d+(?:[.,]\d+)?\s*(?:tnd|dt|dinars?)?\s*', msg))

        if range_match or (num_match and (is_pure_number or any(k in msg for k in budget_keywords))):
            if range_match:
                b1 = float(range_match.group(1).replace(',', '.'))
                b2 = float(range_match.group(2).replace(',', '.'))
                min_budget, max_budget = min(b1, b2), max(b1, b2)
                budget_label = "entre %.3f et %.3f TND" % (min_budget, max_budget)
            else:
                min_budget = 0.0
                max_budget = float(num_match.group(1).replace(',', '.'))
                budget_label = "jusqu'à %.3f TND" % max_budget

            offres = Produit.search([
                ('active', '=', True),
                ('stock', '>', 0),
                ('prix_unitaire', '>=', min_budget),
                ('prix_unitaire', '<=', max_budget),
            ], order='prix_unitaire desc')

            if offres:
                top_offres = offres[:5]
                lines = ["💰 Offres adaptées à votre budget (%s) :" % budget_label]
                for idx, p in enumerate(top_offres, start=1):
                    reste = max_budget - p.prix_unitaire
                    tags = ', '.join(p.etiquette_ids.mapped('name'))
                    tag_info = " [%s]" % tags if tags else ""
                    lines.append(
                        "%d. %s%s — %.3f TND (Stock : %d | Reste : %.3f TND)"
                        % (idx, p.name, tag_info, p.prix_unitaire, p.stock, reste)
                    )

                # Proposer un pack combiné de 2 produits si possible dans le budget
                best_pack = None
                best_pack_total = -1.0
                offre_list = list(offres)
                for i in range(len(offre_list)):
                    for j in range(i + 1, len(offre_list)):
                        total_pair = offre_list[i].prix_unitaire + offre_list[j].prix_unitaire
                        if min_budget <= total_pair <= max_budget and total_pair > best_pack_total:
                            best_pack_total = total_pair
                            best_pack = (offre_list[i], offre_list[j])

                if best_pack:
                    lines.append(
                        "\n🎁 Idée Pack dans votre budget : %s + %s = %.3f TND (Économie restante : %.3f TND)"
                        % (best_pack[0].name, best_pack[1].name, best_pack_total, max_budget - best_pack_total)
                    )

                lines.append("\nCliquez sur « + Panier » ci-dessous pour commander !")
                return _json_response({
                    'success': True,
                    'reply': '\n'.join(lines),
                    'produits': [_serialize_produit(p) for p in top_offres],
                    'commande': None,
                    'suggestions': default_suggestions,
                })

            cheapest = Produit.search([('active', '=', True), ('stock', '>', 0)], order='prix_unitaire asc', limit=1)
            if cheapest:
                reply = (
                    "😕 Aucun produit en stock n'est disponible %s.\n"
                    "💡 Notre offre la plus accessible actuellement est « %s » à %.3f TND."
                ) % (budget_label, cheapest.name, cheapest.prix_unitaire)
                return _json_response({
                    'success': True,
                    'reply': reply,
                    'produits': [_serialize_produit(cheapest)],
                    'commande': None,
                    'suggestions': default_suggestions,
                })
            return _json_response({
                'success': True,
                'reply': "Aucun produit n'est actuellement en stock dans la boutique.",
                'produits': [],
                'commande': None,
                'suggestions': default_suggestions,
            })

        if any(w in msg for w in ('pas cher', 'meilleur prix', 'moins cher', 'économique', 'economique', 'promo')):
            cheap_prods = Produit.search([('active', '=', True), ('stock', '>', 0)], order='prix_unitaire asc', limit=4)
            if cheap_prods:
                lines = ["🏷️ Voici nos offres les plus avantageuses actuellement en stock :"]
                for p in cheap_prods:
                    lines.append("• %s — %.3f TND (Stock : %d)" % (p.name, p.prix_unitaire, p.stock))
                return _json_response({
                    'success': True,
                    'reply': '\n'.join(lines),
                    'produits': [_serialize_produit(p) for p in cheap_prods],
                    'commande': None,
                    'suggestions': default_suggestions,
                })

        # 3. Alertes de stock / Ruptures
        if any(w in msg for w in ('rupture', 'alerte', 'faible', 'manque')):
            ruptures = Produit.search([('active', '=', True), ('etat_stock', '=', 'rupture')], limit=5)
            faibles = Produit.search([('active', '=', True), ('etat_stock', '=', 'faible')], limit=5)
            parts = []
            if ruptures:
                parts.append("🔴 En rupture (%d) : %s" % (len(ruptures), ', '.join(ruptures.mapped('name'))))
            if faibles:
                parts.append("🟠 Stock faible (%d) : %s" % (len(faibles), ', '.join(faibles.mapped('name'))))
            if not parts:
                parts.append("🟢 Tous les produits actifs ont un niveau de stock sain !")
            return _json_response({
                'success': True,
                'reply': '\n'.join(parts),
                'produits': [_serialize_produit(p) for p in (ruptures | faibles)],
                'commande': None,
                'suggestions': default_suggestions,
            })

        # 4. Produits disponibles
        if 'disponible' in msg or 'catalogue' in msg or 'tous les produits' in msg:
            prods = Produit.search([('active', '=', True), ('stock', '>', 0)], order='name asc', limit=6)
            if not prods:
                reply = "Aucun produit en stock pour le moment. Ajoutez-en depuis le Back-Office Odoo !"
            else:
                reply = "Voici %d produit(s) actuellement disponibles en stock :" % len(prods)
            return _json_response({
                'success': True,
                'reply': reply,
                'produits': [_serialize_produit(p) for p in prods],
                'commande': None,
                'suggestions': default_suggestions,
            })

        # 5. Catégories
        if 'catégorie' in msg or 'categorie' in msg or 'rayon' in msg:
            cats = Categorie.search([], order='name asc')
            if not cats:
                reply = "Aucune catégorie n'est encore créée dans Odoo."
            else:
                lines = ["📂 Catégories disponibles (%d) :" % len(cats)]
                for c in cats:
                    lines.append("• %s (%d produit(s))" % (c.name, c.nb_produits))
                reply = '\n'.join(lines)
            return _json_response({
                'success': True,
                'reply': reply,
                'produits': [],
                'commande': None,
                'suggestions': default_suggestions,
            })

        # 6. Statistiques / Résumé
        if any(w in msg for w in ('stat', 'résumé', 'resume', 'vente', 'chiffre', 'bilan', 'combien')):
            nb_prod = Produit.search_count([('active', '=', True)])
            nb_client = Client.search_count([])
            cmds_valides = Commande.search([('state', 'in', ('valide', 'paye', 'livre'))])
            ca_total = sum(cmds_valides.mapped('montant_ttc'))
            nb_paniers = Commande.search_count([('state', '=', 'panier')])
            reply = (
                "📊 Résumé en direct d'Odoo :\n"
                "• Produits actifs : %d\n"
                "• Clients inscrits : %d\n"
                "• Commandes confirmées : %d\n"
                "• Paniers en cours : %d\n"
                "• Chiffre d'affaires TTC : %.3f TND"
            ) % (nb_prod, nb_client, len(cmds_valides), nb_paniers, ca_total)
            return _json_response({
                'success': True,
                'reply': reply,
                'produits': [],
                'commande': None,
                'suggestions': default_suggestions,
            })

        # 7. Paiement / Livraison / TVA
        if any(w in msg for w in ('paiement', 'payer', 'livraison', 'tva', 'mode')):
            reply = (
                "💳 Modes de paiement acceptés :\n"
                "• Carte bancaire\n"
                "• Virement bancaire\n"
                "• Paiement à la livraison\n\n"
                "La TVA standard appliquée est de 19 %."
            )
            return _json_response({
                'success': True,
                'reply': reply,
                'produits': [],
                'commande': None,
                'suggestions': default_suggestions,
            })

        # 8. Recherche intelligente de produits par mots-clés
        stop_words = {'je', 'veux', 'chercher', 'cherche', 'prix', 'de', 'du', 'des', 'le', 'la', 'les', 'un', 'une', 'avez', 'vous', 'est', 'ce', 'que', 'quel', 'quelle', 'pour', 'sur'}
        keywords = [w for w in re.findall(r'[a-zA-ZÀ-ÿ0-9_-]{2,}', msg) if w not in stop_words]
        found = Produit.browse()
        for kw_term in keywords[:4]:
            matches = Produit.search([
                ('active', '=', True),
                '|', '|',
                ('name', 'ilike', kw_term),
                ('reference', 'ilike', kw_term),
                ('description', 'ilike', kw_term),
            ], limit=5)
            found |= matches

        if found:
            reply = "🔎 J'ai trouvé %d produit(s) correspondant à votre recherche :" % len(found)
            return _json_response({
                'success': True,
                'reply': reply,
                'produits': [_serialize_produit(p) for p in found[:5]],
                'commande': None,
                'suggestions': default_suggestions,
            })

        return _json_response({
            'success': True,
            'reply': (
                "Je n'ai pas trouvé de résultat exact pour « %s ».\n"
                "Essayez avec un nom de produit, un numéro de commande (ex: CMD/2026/00001), ou cliquez sur une suggestion ci-dessous."
            ) % raw_msg,
            'produits': [],
            'commande': None,
            'suggestions': default_suggestions,
        })
