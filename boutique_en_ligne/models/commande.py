# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class BoutiqueCommande(models.Model):
    _name = 'boutique.commande'
    _description = 'Commande de la boutique'
    _order = 'date_commande desc, id desc'
    _PAYMENT_FIELDS = {
        'mode_paiement',
        'mode_paiement_solde',
        'mode_paiement_solde_details',
        'montant_avance_demande',
        'montant_avance_paye',
        'montant_solde_paye',
        'etat_paiement_avance',
        'konnect_payment_ref',
        'date_avance_paiement',
        'date_solde_paiement',
        'date_paiement',
    }

    name = fields.Char(string='Numéro', readonly=True, copy=False, default='Nouveau')
    code_suivi = fields.Char(string='ID de suivi', readonly=True, copy=False, index=True)
    client_id = fields.Many2one('boutique.client', string='Client', required=True,
                                ondelete='restrict')
    company_id = fields.Many2one('res.company', string='Société',
                                 default=lambda self: self.env.company)
    date_commande = fields.Datetime(string='Date de commande', default=fields.Datetime.now,
                                    required=True)
    date_paiement = fields.Datetime(string='Date de paiement', readonly=True, copy=False)
    mode_paiement = fields.Selection([
        ('manuel', 'Paiement manuel (validation administrateur)'),
        ('konnect', 'Konnect (historique)'),
        ('carte', 'Carte bancaire'),
        ('virement', 'Virement'),
        ('livraison', 'Paiement à la livraison'),
    ], string='Mode de paiement', default='carte')
    mode_paiement_solde = fields.Selection([
        ('virement', 'Virement bancaire'),
        ('especes', 'Espèces à la livraison'),
        ('carte_tpe', 'Carte via terminal'),
        ('autre', 'Autre'),
    ], string='Mode de paiement du solde', copy=False)
    mode_paiement_solde_details = fields.Char(string='Détail du mode de paiement', copy=False)
    montant_avance_demande = fields.Float(string='Avance demandée', digits=(12, 3),
                                          default=0.0, copy=False)
    montant_avance_paye = fields.Float(string='Avance payée', digits=(12, 3),
                                       default=0.0, readonly=True, copy=False)
    montant_solde_paye = fields.Float(string='Solde payé', digits=(12, 3),
                                      default=0.0, readonly=True, copy=False)
    montant_paye = fields.Float(string='Total payé', digits=(12, 3),
                                compute='_compute_paiements')
    montant_restant = fields.Float(string='Reste à encaisser', digits=(12, 3),
                                   compute='_compute_paiements')
    montant_solde_prevu = fields.Float(string='Solde prévu après avance', digits=(12, 3),
                                       compute='_compute_paiements')
    etat_paiement_avance = fields.Selection([
        ('non_requis', 'Non requis'),
        ('en_attente', 'En attente'),
        ('paye', 'Payée'),
        ('echoue', 'Échec'),
    ], string="État de l'avance", default='non_requis', readonly=True, copy=False)
    date_avance_paiement = fields.Datetime(string="Date de paiement de l'avance",
                                           readonly=True, copy=False)
    date_solde_paiement = fields.Datetime(string='Date de paiement du solde',
                                          readonly=True, copy=False)
    konnect_payment_ref = fields.Char(string='Référence Konnect (historique)', readonly=True,
                                      copy=False, index=True)
    note = fields.Text(string='Notes')

    # Workflow : champ state avec 5 états (élément obligatoire 2.3)
    state = fields.Selection([
        ('panier', 'Panier'),
        ('valide', 'Validé'),
        ('paye', 'Payé'),
        ('livre', 'Livré'),
        ('annule', 'Annulé'),
    ], string='État', default='panier', required=True, copy=False)

    ligne_ids = fields.One2many('boutique.commande.ligne', 'commande_id', string='Lignes',
                                copy=True)
    taux_tva = fields.Float(string='TVA (%)', default=19.0)

    # Champs calculés (élément obligatoire 2.1)
    montant_ht = fields.Float(string='Montant HT', digits=(12, 3),
                              compute='_compute_montants', store=True)
    montant_tva = fields.Float(string='TVA', digits=(12, 3),
                               compute='_compute_montants', store=True)
    montant_ttc = fields.Float(string='Montant TTC', digits=(12, 3),
                               compute='_compute_montants', store=True)
    nb_articles = fields.Integer(string="Nombre d'articles", compute='_compute_nb_articles')

    @api.depends('ligne_ids.sous_total', 'taux_tva')
    def _compute_montants(self):
        for cmd in self:
            ht = sum(cmd.ligne_ids.mapped('sous_total'))
            cmd.montant_ht = ht
            cmd.montant_tva = ht * cmd.taux_tva / 100.0
            cmd.montant_ttc = ht + cmd.montant_tva

    @api.depends(
        'montant_ttc',
        'montant_avance_demande',
        'montant_avance_paye',
        'montant_solde_paye',
        'state',
    )
    def _compute_paiements(self):
        for cmd in self:
            montant_paye = cmd.montant_avance_paye + cmd.montant_solde_paye
            if (
                not cmd.montant_avance_demande
                and not montant_paye
                and cmd.state in ('paye', 'livre')
            ):
                montant_paye = cmd.montant_ttc
            cmd.montant_paye = round(montant_paye, 3)
            cmd.montant_restant = round(max(cmd.montant_ttc - cmd.montant_paye, 0.0), 3)
            montant_solde_prevu = (
                cmd.montant_ttc - cmd.montant_avance_demande - cmd.montant_solde_paye
            )
            if (
                not cmd.montant_avance_demande
                and not cmd.montant_solde_paye
                and cmd.state in ('paye', 'livre')
            ):
                montant_solde_prevu = 0.0
            cmd.montant_solde_prevu = round(max(montant_solde_prevu, 0.0), 3)

    @api.depends('ligne_ids.quantite')
    def _compute_nb_articles(self):
        for cmd in self:
            cmd.nb_articles = sum(cmd.ligne_ids.mapped('quantite'))

    # Contrainte (élément obligatoire 2.1)
    _tva_valide = models.Constraint('CHECK(taux_tva >= 0 AND taux_tva <= 100)',
                                    'Le taux de TVA doit être compris entre 0 et 100.')
    _code_suivi_unique = models.Constraint('UNIQUE(code_suivi)',
                                           "L'ID de suivi doit être unique.")

    @api.constrains(
        'montant_avance_demande',
        'montant_avance_paye',
        'montant_solde_paye',
        'montant_ttc',
    )
    def _check_montants_paiement(self):
        for cmd in self:
            if min(cmd.montant_avance_demande, cmd.montant_avance_paye, cmd.montant_solde_paye) < 0:
                raise ValidationError("Les montants de paiement ne peuvent pas être négatifs.")
            if cmd.montant_avance_demande > cmd.montant_ttc + 0.001:
                raise ValidationError("L'avance ne peut pas dépasser le montant total de la commande.")
            if cmd.montant_avance_paye + cmd.montant_solde_paye > cmd.montant_ttc + 0.001:
                raise ValidationError("Le montant payé ne peut pas dépasser le total de la commande.")

    # Séquence (élément obligatoire 2.5)
    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and not self.env.user.has_group('base.group_system'):
            if any(vals.get('state') not in (None, False, 'panier') for vals in vals_list):
                raise AccessError("Seul un administrateur peut créer une commande à un autre état.")
            if any(self._PAYMENT_FIELDS.intersection(vals) for vals in vals_list):
                raise AccessError("Seul un administrateur peut définir les informations de paiement.")
        for vals in vals_list:
            if not vals.get('name') or vals['name'] == 'Nouveau':
                vals['name'] = self.env['ir.sequence'].next_by_code('boutique.commande') or 'Nouveau'
        records = super().create(vals_list)
        for cmd in records:
            if not cmd.code_suivi:
                year = (cmd.date_commande or fields.Datetime.now()).year
                cmd.code_suivi = f'TRK-{year}-{cmd.id:05d}'
        return records

    def _check_admin_access(self):
        if not self.env.su and not self.env.user.has_group('base.group_system'):
            raise AccessError("Cette action est réservée à l'administrateur.")

    def write(self, vals):
        is_admin = self.env.su or self.env.user.has_group('base.group_system')
        if not is_admin:
            if 'state' in vals:
                raise AccessError("Seul un administrateur peut modifier directement l'état d'une commande.")
            if self._PAYMENT_FIELDS.intersection(vals):
                raise AccessError("Seul un administrateur peut modifier les informations de paiement.")
        return super().write(vals)

    @api.model
    def _generer_codes_suivi_manquants(self):
        cmds = self.search([('code_suivi', '=', False)])
        for cmd in cmds:
            year = (cmd.date_commande or fields.Datetime.now()).year
            cmd.code_suivi = f'TRK-{year}-{cmd.id:05d}'
        return True

    def unlink(self):
        for cmd in self:
            if cmd.state != 'panier':
                cmd._check_admin_access()
            if cmd.state not in ('panier', 'annule'):
                raise UserError("Seules les commandes au stade « Panier » ou « Annulé » "
                                "peuvent être supprimées.")
        return super().unlink()

    # ------------------------------------------------------------------
    # Transitions du workflow (boutons type="object")
    # ------------------------------------------------------------------
    def action_valider(self):
        """Panier -> Validé. EFFET CROISÉ : décrémente le stock des produits."""
        for cmd in self:
            if cmd.state != 'panier':
                raise UserError("Seul un panier peut être validé.")
            if not cmd.ligne_ids:
                raise UserError("Le panier %s est vide." % cmd.name)
            for ligne in cmd.ligne_ids:
                if ligne.quantite > ligne.produit_id.stock:
                    raise UserError(
                        "Stock insuffisant pour « %s » : %s demandé(s), %s disponible(s)."
                        % (ligne.produit_id.name, ligne.quantite, ligne.produit_id.stock))
            super(BoutiqueCommande, cmd).write({'state': 'valide'})
            for ligne in cmd.ligne_ids:
                ligne.produit_id.stock -= ligne.quantite
        return True

    def action_payer(self):
        """Enregistre le solde restant. Seul l'administrateur peut confirmer l'encaissement."""
        self._check_admin_access()
        for cmd in self:
            if cmd.state not in ('valide', 'livre'):
                raise UserError("Seule une commande validée ou livrée peut être réglée.")
            if cmd.montant_avance_demande and cmd.etat_paiement_avance != 'paye':
                raise UserError("L'avance doit être confirmée avant d'enregistrer le solde.")

            montant_restant = cmd.montant_restant
            if montant_restant <= 0:
                if cmd.state == 'valide':
                    cmd.write({'state': 'paye', 'date_paiement': fields.Datetime.now()})
                continue

            mode_solde = cmd.mode_paiement_solde
            if not mode_solde and not cmd.montant_avance_demande:
                mode_solde = {
                    'carte': 'carte_tpe',
                    'virement': 'virement',
                    'livraison': 'especes',
                }.get(cmd.mode_paiement)
            if not mode_solde:
                raise UserError("Veuillez choisir le mode de paiement du solde.")
            if mode_solde == 'autre' and not cmd.mode_paiement_solde_details:
                raise UserError("Veuillez préciser le mode de paiement du solde.")

            vals = {
                'montant_solde_paye': cmd.montant_solde_paye + montant_restant,
                'date_solde_paiement': fields.Datetime.now(),
            }
            if not cmd.mode_paiement_solde:
                vals['mode_paiement_solde'] = mode_solde
            if cmd.state == 'valide':
                vals.update({
                    'state': 'paye',
                    'date_paiement': fields.Datetime.now(),
                })
            cmd.write(vals)
        return True

    def _confirmer_avance_konnect(self, payment_ref, montant):
        self._check_admin_access()
        for cmd in self:
            if cmd.konnect_payment_ref != payment_ref:
                raise UserError("La référence Konnect ne correspond pas à cette commande.")
            cmd._enregistrer_avance_confirmee(montant)
        return True

    def action_confirmer_avance_manuellement(self):
        self._check_admin_access()
        for cmd in self:
            if cmd.mode_paiement != 'manuel':
                raise UserError("Cette commande n'utilise pas le paiement manuel.")
            if cmd.etat_paiement_avance != 'en_attente':
                raise UserError("Seule une avance en attente peut être confirmée.")
            cmd._enregistrer_avance_confirmee(cmd.montant_avance_demande)
        return True

    def _enregistrer_avance_confirmee(self, montant):
        self._check_admin_access()
        for cmd in self:
            if cmd.state in ('panier', 'annule'):
                raise UserError("Cette commande ne peut plus recevoir de paiement.")
            if cmd.etat_paiement_avance == 'paye':
                continue
            if cmd.montant_avance_demande <= 0:
                raise UserError("Aucune avance n'est demandée pour cette commande.")
            if round(montant, 3) != round(cmd.montant_avance_demande, 3):
                raise UserError("Le montant reçu ne correspond pas à l'avance demandée.")

            now = fields.Datetime.now()
            vals = {
                'montant_avance_paye': montant,
                'etat_paiement_avance': 'paye',
                'date_avance_paiement': now,
            }
            if round(cmd.montant_ttc - montant - cmd.montant_solde_paye, 3) <= 0:
                vals.update({
                    'state': 'paye',
                    'date_paiement': now,
                })
            cmd.write(vals)
        return True

    def action_livrer(self):
        """Livraison après paiement complet ou après confirmation de l'avance."""
        self._check_admin_access()
        for cmd in self:
            paiement_complet = cmd.state == 'paye'
            avance_confirmee = (
                cmd.state == 'valide'
                and cmd.etat_paiement_avance == 'paye'
                and cmd.montant_avance_paye > 0
            )
            if not (paiement_complet or avance_confirmee):
                raise UserError("La livraison nécessite au moins une avance confirmée.")
            cmd.state = 'livre'
        return True

    def action_annuler(self):
        """Annulation. EFFET CROISÉ : restitue le stock si la commande était validée."""
        self._check_admin_access()
        for cmd in self:
            if cmd.state == 'livre':
                raise UserError("Une commande livrée ne peut plus être annulée.")
            if cmd.state == 'annule':
                continue
            if cmd.montant_paye > 0:
                raise UserError(
                    "Cette commande a déjà reçu un paiement. Remboursez le client avant de l'annuler."
                )
            if cmd.state in ('valide', 'paye'):
                for ligne in cmd.ligne_ids:
                    ligne.produit_id.stock += ligne.quantite
            cmd.state = 'annule'
        return True

    def action_remettre_panier(self):
        """Annulé -> Panier."""
        self._check_admin_access()
        for cmd in self:
            if cmd.state != 'annule':
                raise UserError("Seule une commande annulée peut être remise en panier.")
            cmd.state = 'panier'
        return True

    # ------------------------------------------------------------------
    # Automatisation (cron)
    # ------------------------------------------------------------------
    @api.model
    def _cron_annuler_paniers_abandonnes(self, jours=7):
        limite = fields.Datetime.now() - timedelta(days=jours)
        paniers = self.search([('state', '=', 'panier'), ('date_commande', '<', limite)])
        paniers.sudo().write({'state': 'annule'})
        return True