# -*- coding: utf-8 -*-
from odoo import fields, models


class BoutiqueEtiquette(models.Model):
    _name = 'boutique.etiquette'
    _description = 'Étiquette de produit'
    _order = 'name'

    name = fields.Char(string='Étiquette', required=True)
    color = fields.Integer(string='Couleur')

    _name_uniq = models.Constraint('UNIQUE(name)', 'Cette étiquette existe déjà.')