# -*- coding: utf-8 -*-
from odoo import api, fields, models


class BoutiqueClient(models.Model):
    _name = 'boutique.client'
    _description = 'Client de la boutique'
    _inherits = {'res.partner': 'partner_id'}
    _order = 'id desc'

    # Héritage par délégation vers res.partner (élément obligatoire 2.2)
    partner_id = fields.Many2one('res.partner', string='Contact', required=True,
                                 ondelete='cascade')
    date_inscription = fields.Date(string="Date d'inscription", default=fields.Date.context_today)
    commande_ids = fields.One2many('boutique.commande', 'client_id', string='Commandes')
    nb_commandes = fields.Integer(string='Nombre de commandes',
                                  compute='_compute_statistiques', store=True)
    total_depense = fields.Float(string='Total dépensé (TND)', digits=(12, 3),
                                 compute='_compute_statistiques', store=True)

    @api.depends('commande_ids.state', 'commande_ids.montant_ttc', 'commande_ids.montant_paye')
    def _compute_statistiques(self):
        for client in self:
            commandes = client.commande_ids.filtered(lambda c: c.state != 'annule')
            client.nb_commandes = len(commandes)
            client.total_depense = sum(commandes.mapped('montant_paye'))

    def action_view_commandes(self):
        self.ensure_one()
        return {
            'name': 'Commandes de %s' % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 'boutique.commande',
            'view_mode': 'kanban,list,form',
            'domain': [('client_id', '=', self.id)],
            'context': {'default_client_id': self.id},
        }
