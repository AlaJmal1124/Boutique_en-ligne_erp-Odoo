# -*- coding: utf-8 -*-
from odoo import api, fields, models


class BoutiqueCategorie(models.Model):
    _name = 'boutique.categorie'
    _description = 'Catégorie de produits'
    _order = 'name'

    name = fields.Char(string='Nom', required=True)
    description = fields.Text(string='Description')
    produit_ids = fields.One2many('boutique.produit', 'categorie_id', string='Produits')
    nb_produits = fields.Integer(string='Nombre de produits', compute='_compute_nb_produits')

    _name_uniq = models.Constraint('UNIQUE(name)', 'Cette catégorie existe déjà.')

    @api.depends('produit_ids')
    def _compute_nb_produits(self):
        for cat in self:
            cat.nb_produits = len(cat.produit_ids)

    def action_view_produits(self):
        self.ensure_one()
        return {
            'name': 'Produits : %s' % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 'boutique.produit',
            'view_mode': 'kanban,list,form',
            'domain': [('categorie_id', '=', self.id)],
            'context': {'default_categorie_id': self.id},
        }
