# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class BoutiqueProduit(models.Model):
    _name = 'boutique.produit'
    _description = 'Produit de la boutique'
    _order = 'name'

    name = fields.Char(string='Nom du produit', required=True)
    reference = fields.Char(string='Référence', readonly=True, copy=False, default='Nouveau')
    active = fields.Boolean(string='Actif', default=True)
    description = fields.Text(string='Description')

    # Champ image (élément obligatoire 2.1)
    image_1920 = fields.Image(string='Image', max_width=1920, max_height=1920)
    image_128 = fields.Image(string='Miniature', related='image_1920',
                             max_width=128, max_height=128, store=True)

    prix_unitaire = fields.Float(string='Prix unitaire (TND)', digits=(12, 3), required=True)
    stock = fields.Integer(string='Stock disponible', default=0)
    seuil_alerte = fields.Integer(string="Seuil d'alerte", default=5)

    # Champ calculé (élément obligatoire 2.1)
    etat_stock = fields.Selection([
        ('disponible', 'Disponible'),
        ('faible', 'Stock faible'),
        ('rupture', 'Rupture'),
    ], string='État du stock', compute='_compute_etat_stock', store=True)

    quantite_vendue = fields.Integer(string='Quantité vendue', compute='_compute_quantite_vendue')

    # Relations
    categorie_id = fields.Many2one('boutique.categorie', string='Catégorie', ondelete='restrict')
    etiquette_ids = fields.Many2many('boutique.etiquette', string='Étiquettes')
    ligne_ids = fields.One2many('boutique.commande.ligne', 'produit_id', string='Lignes de commande')

    # Contraintes SQL (models.Constraint)
    _prix_positif = models.Constraint('CHECK(prix_unitaire >= 0)',
                                      'Le prix unitaire ne peut pas être négatif.')
    _stock_positif = models.Constraint('CHECK(stock >= 0)',
                                       'Le stock ne peut pas être négatif.')

    @api.depends('stock', 'seuil_alerte')
    def _compute_etat_stock(self):
        for prod in self:
            if prod.stock <= 0:
                prod.etat_stock = 'rupture'
            elif prod.stock <= prod.seuil_alerte:
                prod.etat_stock = 'faible'
            else:
                prod.etat_stock = 'disponible'

    @api.depends('ligne_ids.quantite', 'ligne_ids.commande_id.state')
    def _compute_quantite_vendue(self):
        for prod in self:
            lignes = prod.ligne_ids.filtered(
                lambda l: l.commande_id.state in ('valide', 'paye', 'livre'))
            prod.quantite_vendue = sum(lignes.mapped('quantite'))

    @api.constrains('seuil_alerte')
    def _check_seuil_alerte(self):
        for prod in self:
            if prod.seuil_alerte < 0:
                raise ValidationError("Le seuil d'alerte ne peut pas être négatif.")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('reference') or vals['reference'] == 'Nouveau':
                vals['reference'] = self.env['ir.sequence'].next_by_code('boutique.produit') or 'Nouveau'
        return super().create(vals_list)

    def action_view_ventes(self):
        self.ensure_one()
        return {
            'name': 'Lignes de vente : %s' % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 'boutique.commande.ligne',
            'view_mode': 'list',
            'domain': [('produit_id', '=', self.id)],
            'context': {'default_produit_id': self.id},
        }
