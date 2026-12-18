# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class BoutiqueCommandeLigne(models.Model):
    _name = 'boutique.commande.ligne'
    _description = 'Ligne de commande'
    _order = 'commande_id, id'

    commande_id = fields.Many2one('boutique.commande', string='Commande', required=True,
                                  ondelete='cascade')
    produit_id = fields.Many2one('boutique.produit', string='Produit', required=True,
                                 ondelete='restrict')
    quantite = fields.Integer(string='Quantité', default=1, required=True)
    prix_unitaire = fields.Float(string='Prix unitaire', digits=(12, 3),
                                 compute='_compute_prix_unitaire', store=True,
                                 readonly=False, precompute=True)
    remise = fields.Float(string='Remise (%)', default=0.0)
    sous_total = fields.Float(string='Sous-total', digits=(12, 3),
                              compute='_compute_sous_total', store=True)
    state = fields.Selection(related='commande_id.state', string='État de la commande',
                             store=True)

    _quantite_positive = models.Constraint('CHECK(quantite > 0)',
                                           'La quantité doit être strictement positive.')
    _remise_valide = models.Constraint('CHECK(remise >= 0 AND remise <= 100)',
                                       'La remise doit être comprise entre 0 et 100 %.')
    _produit_unique = models.Constraint('UNIQUE(commande_id, produit_id)',
                                        'Ce produit est déjà présent dans la commande.')

    @api.depends('produit_id')
    def _compute_prix_unitaire(self):
        for ligne in self:
            ligne.prix_unitaire = ligne.produit_id.prix_unitaire if ligne.produit_id else 0.0

    @api.depends('quantite', 'prix_unitaire', 'remise')
    def _compute_sous_total(self):
        for ligne in self:
            ligne.sous_total = (ligne.quantite or 0) * (ligne.prix_unitaire or 0.0) * (1 - (ligne.remise or 0.0) / 100.0)

    @api.constrains('quantite', 'produit_id')
    def _check_stock_panier(self):
        """Contrainte de stock : un panier ne peut pas dépasser le stock disponible."""
        for ligne in self:
            if ligne.commande_id.state == 'panier' and ligne.produit_id and ligne.quantite > ligne.produit_id.stock:
                raise ValidationError(
                    "Stock insuffisant pour « %s » : %s disponible(s)."
                    % (ligne.produit_id.name, ligne.produit_id.stock))