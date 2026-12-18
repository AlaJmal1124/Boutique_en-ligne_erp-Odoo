# -*- coding: utf-8 -*-
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import HttpCase, TransactionCase

from ..controllers.api import _amount_to_millimes


class TestBoutiqueEnLigne(TransactionCase):
    """Tests unitaires couvrant les modèles, contraintes, séquences et workflow."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.categorie = cls.env['boutique.categorie'].create({
            'name': 'Informatique Test',
            'description': 'Catégorie de test',
        })
        cls.etiquette = cls.env['boutique.etiquette'].create({
            'name': 'Promo Test',
        })
        cls.produit = cls.env['boutique.produit'].create({
            'name': 'PC Portable Test',
            'prix_unitaire': 2000.0,
            'stock': 10,
            'seuil_alerte': 3,
            'categorie_id': cls.categorie.id,
            'etiquette_ids': [(4, cls.etiquette.id)],
        })
        cls.partner = cls.env['res.partner'].create({
            'name': 'Client Test',
            'email': 'client.test@example.com',
        })
        cls.client = cls.env['boutique.client'].create({
            'partner_id': cls.partner.id,
        })
        cls.regular_user = cls.env['res.users'].create({
            'name': 'Boutique Test User',
            'login': 'boutique_test_user',
            'group_ids': [(6, 0, [cls.env.ref('base.group_user').id])],
        })

    def test_01_sequences_and_computed_stock(self):
        """Vérifie la génération des séquences et le calcul de etat_stock."""
        self.assertNotEqual(self.produit.reference, 'Nouveau')
        self.assertEqual(self.produit.etat_stock, 'disponible')

        self.produit.stock = 2
        self.assertEqual(self.produit.etat_stock, 'faible')

        self.produit.stock = 0
        self.assertEqual(self.produit.etat_stock, 'rupture')

    def test_02_constraints(self):
        """Vérifie les contraintes métier et la protection contre le stock négatif."""
        with self.assertRaises(ValidationError):
            self.produit.seuil_alerte = -1

        cmd = self.env['boutique.commande'].create({'client_id': self.client.id})
        self.env['boutique.commande.ligne'].create({
            'commande_id': cmd.id,
            'produit_id': self.produit.id,
            'quantite': 999,
        })
        with self.assertRaises(UserError):
            cmd.action_valider()

    def test_03_workflow_and_cross_effect(self):
        """Vérifie le workflow complet et l'effet croisé sur le stock produit."""
        cmd = self.env['boutique.commande'].create({
            'client_id': self.client.id,
            'taux_tva': 19.0,
        })
        self.assertNotEqual(cmd.name, 'Nouveau')
        self.assertEqual(cmd.state, 'panier')

        self.env['boutique.commande.ligne'].create({
            'commande_id': cmd.id,
            'produit_id': self.produit.id,
            'quantite': 3,
        })
        self.assertAlmostEqual(cmd.montant_ht, 6000.0, places=3)
        self.assertAlmostEqual(cmd.montant_tva, 1140.0, places=3)
        self.assertAlmostEqual(cmd.montant_ttc, 7140.0, places=3)

        # Validation -> décrémente le stock (10 -> 7)
        cmd.action_valider()
        self.assertEqual(cmd.state, 'valide')
        self.assertEqual(self.produit.stock, 7)

        # Paiement -> Livraison
        cmd.action_payer()
        self.assertEqual(cmd.state, 'paye')
        self.assertEqual(cmd.montant_solde_prevu, 0.0)
        cmd.action_livrer()
        self.assertEqual(cmd.state, 'livre')


    def test_04_cancel_restores_stock(self):
        """Vérifie que l'annulation d'une commande validée restitue le stock."""
        cmd = self.env['boutique.commande'].create({'client_id': self.client.id})
        self.env['boutique.commande.ligne'].create({
            'commande_id': cmd.id,
            'produit_id': self.produit.id,
            'quantite': 4,
        })
        cmd.action_valider()
        self.assertEqual(self.produit.stock, 6)

        cmd.action_annuler()
        self.assertEqual(cmd.state, 'annule')
        self.assertEqual(self.produit.stock, 10)

    def test_05_regular_user_can_validate_but_cannot_process_orders(self):
        """Les utilisateurs internes valident, mais l'administration traite les commandes."""
        Commande = self.env['boutique.commande'].with_user(self.regular_user)
        with self.assertRaises(AccessError):
            Commande.create({
                'client_id': self.client.id,
                'state': 'paye',
            })
        with self.assertRaises(AccessError):
            Commande.create({
                'client_id': self.client.id,
                'montant_avance_demande': 500.0,
            })

        cmd = self.env['boutique.commande'].create({'client_id': self.client.id})
        self.env['boutique.commande.ligne'].create({
            'commande_id': cmd.id,
            'produit_id': self.produit.id,
            'quantite': 1,
        })
        cmd.with_user(self.regular_user).action_valider()
        self.assertEqual(cmd.state, 'valide')

        with self.assertRaises(AccessError):
            cmd.with_user(self.regular_user).action_payer()
        with self.assertRaises(AccessError):
            cmd.with_user(self.regular_user).write({'state': 'paye'})
        with self.assertRaises(AccessError):
            cmd.with_user(self.regular_user).write({'etat_paiement_avance': 'paye'})
        with self.assertRaises(AccessError):
            cmd.with_user(self.regular_user).action_annuler()

    def test_06_partial_advance_and_balance_at_delivery(self):
        """L'avance confirmée autorise la livraison et le solde reste dû jusqu'à son encaissement."""
        cmd = self.env['boutique.commande'].create({
            'client_id': self.client.id,
            'mode_paiement': 'konnect',
            'mode_paiement_solde': 'especes',
        })
        self.env['boutique.commande.ligne'].create({
            'commande_id': cmd.id,
            'produit_id': self.produit.id,
            'quantite': 1,
        })
        cmd.write({
            'montant_avance_demande': 500.0,
            'etat_paiement_avance': 'en_attente',
            'konnect_payment_ref': 'konnect-test-payment',
        })
        cmd.action_valider()
        cmd._confirmer_avance_konnect('konnect-test-payment', 500.0)

        self.assertEqual(cmd.state, 'valide')
        self.assertAlmostEqual(cmd.montant_avance_paye, 500.0, places=3)
        self.assertAlmostEqual(cmd.montant_restant, 1880.0, places=3)
        with self.assertRaises(UserError):
            cmd.action_annuler()

        cmd.action_livrer()
        self.assertEqual(cmd.state, 'livre')
        self.assertAlmostEqual(cmd.montant_restant, 1880.0, places=3)
        cmd.action_payer()
        self.assertEqual(cmd.state, 'livre')
        self.assertAlmostEqual(cmd.montant_paye, cmd.montant_ttc, places=3)
        self.assertEqual(cmd.montant_restant, 0.0)

    def test_07_advance_amount_uses_tnd_millimes(self):
        self.assertEqual(_amount_to_millimes('12.345'), 12345)
        for invalid_amount in ('NaN', '0', '-1', '1.2345'):
            with self.subTest(amount=invalid_amount):
                with self.assertRaises(UserError):
                    _amount_to_millimes(invalid_amount)

    def test_08_full_advance_marks_order_paid(self):
        cmd = self.env['boutique.commande'].create({
            'client_id': self.client.id,
            'mode_paiement': 'konnect',
        })
        self.env['boutique.commande.ligne'].create({
            'commande_id': cmd.id,
            'produit_id': self.produit.id,
            'quantite': 1,
        })
        cmd.write({
            'montant_avance_demande': 2380.0,
            'etat_paiement_avance': 'en_attente',
            'konnect_payment_ref': 'konnect-test-full-payment',
        })
        cmd.action_valider()
        cmd._confirmer_avance_konnect('konnect-test-full-payment', 2380.0)

        self.assertEqual(cmd.state, 'paye')
        self.assertEqual(cmd.montant_restant, 0.0)
        cmd.action_livrer()
        self.assertEqual(cmd.state, 'livre')


    def test_09_manual_advance_requires_admin_confirmation(self):
        cmd = self.env['boutique.commande'].create({
            'client_id': self.client.id,
            'mode_paiement': 'manuel',
            'mode_paiement_solde': 'especes',
        })
        self.env['boutique.commande.ligne'].create({
            'commande_id': cmd.id,
            'produit_id': self.produit.id,
            'quantite': 1,
        })
        cmd.write({
            'montant_avance_demande': 500.0,
            'etat_paiement_avance': 'en_attente',
        })
        cmd.action_valider()

        with self.assertRaises(AccessError):
            cmd.with_user(self.regular_user).action_confirmer_avance_manuellement()
        self.assertEqual(cmd.etat_paiement_avance, 'en_attente')
        self.assertEqual(cmd.montant_avance_paye, 0.0)
        self.assertAlmostEqual(cmd.montant_restant, 2380.0, places=3)
        self.assertAlmostEqual(cmd.montant_solde_prevu, 1880.0, places=3)

        cmd.action_confirmer_avance_manuellement()
        self.assertEqual(cmd.etat_paiement_avance, 'paye')
        self.assertAlmostEqual(cmd.montant_avance_paye, 500.0, places=3)
        self.assertAlmostEqual(cmd.montant_restant, 1880.0, places=3)
        self.assertAlmostEqual(cmd.montant_solde_prevu, 1880.0, places=3)

    def test_10_manual_full_advance_completes_payment(self):
        cmd = self.env['boutique.commande'].create({
            'client_id': self.client.id,
            'mode_paiement': 'manuel',
        })
        self.env['boutique.commande.ligne'].create({
            'commande_id': cmd.id,
            'produit_id': self.produit.id,
            'quantite': 1,
        })
        cmd.write({
            'montant_avance_demande': 2380.0,
            'etat_paiement_avance': 'en_attente',
        })
        cmd.action_valider()
        cmd.action_confirmer_avance_manuellement()

        self.assertEqual(cmd.state, 'paye')
        self.assertEqual(cmd.montant_restant, 0.0)
        cmd.action_livrer()
        self.assertEqual(cmd.state, 'livre')


class TestManualCheckoutHttp(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        category = cls.env['boutique.categorie'].create({'name': 'Catégorie HTTP'})
        cls.product = cls.env['boutique.produit'].create({
            'name': 'Produit paiement manuel',
            'prix_unitaire': 100.0,
            'stock': 5,
            'seuil_alerte': 1,
            'categorie_id': category.id,
        })

    def test_checkout_creates_pending_order_without_gateway(self):
        response = self.url_open('/api/boutique/commandes', json={
            'client': {
                'name': 'Client HTTP',
                'email': 'client.http@example.com',
                'phone': '20000000',
                'city': 'Sfax',
                'street': 'Adresse de test',
            },
            'montant_avance': 10.0,
            'mode_paiement_solde': 'especes',
            'note': 'L’administrateur me contacte pour l’avance.',
            'lignes': [{'produit_id': self.product.id, 'quantite': 1}],
        })

        self.assertEqual(response.status_code, 201, response.text)
        body = response.json()
        self.assertTrue(body['success'])
        self.assertNotIn('payment_url', body)
        self.assertEqual(body['commande']['mode_paiement'], 'manuel')
        self.assertEqual(body['commande']['etat_paiement_avance'], 'en_attente')
        self.assertEqual(body['commande']['state'], 'valide')
        self.assertAlmostEqual(body['commande']['montant_restant'], 119.0, places=3)
        self.assertAlmostEqual(body['commande']['montant_solde_prevu'], 109.0, places=3)
