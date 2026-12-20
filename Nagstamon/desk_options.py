# encoding: utf-8

# Nagstamon - Nagios status monitor for your desktop
# Copyright (C) 2008-2026 Henri Wahl <henri@nagstamon.de> et al.
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA

"""
B-158 to B-164 the settings of the ticket systems of the catalog, in one place for the configuration, the settings
dialog and the adapters

DESKS is {platform: (name, ((option, label, hint, secret, needed), ...))}. Secrets are kept in the keyring.

No GUI imports here.
"""

DESKS = {
    'zendesk': ('Zendesk', (
        ('zendesk_url', 'Address:', 'https://yours.zendesk.com', False, True),
        ('zendesk_email', 'Agent e-mail:', 'e-mail of a dedicated agent', False, True),
        ('zendesk_token', 'API token:', 'API token of Zendesk', True, True))),
    'freshdesk': ('Freshdesk', (
        ('freshdesk_url', 'Address:', 'https://yours.freshdesk.com', False, True),
        ('freshdesk_key', 'API key:', 'API key of a dedicated agent', True, True),
        ('freshdesk_field', 'Marker field:', 'custom text field for the marker, e.g. cf_nagstamon', False, True),
        ('freshdesk_requester', 'Requester:', 'e-mail of the requester of new tickets', False, True))),
    'freshservice': ('Freshservice', (
        ('freshservice_url', 'Address:', 'https://yours.freshservice.com', False, True),
        ('freshservice_key', 'API key:', 'API key of a dedicated agent', True, True),
        ('freshservice_field', 'Marker field:', 'custom text field for the marker', False, True),
        ('freshservice_requester', 'Requester:', 'e-mail of the requester of new tickets', False, True))),
    'hubspot': ('HubSpot', (
        ('hubspot_token', 'Private app token:', 'token with the scope tickets only', True, True),
        ('hubspot_property', 'Marker property:', 'property with unique values for the marker', False, True),
        ('hubspot_pipeline', 'Pipeline:', 'optional, id of the pipeline of new tickets', False, False),
        ('hubspot_stage', 'Stage:', 'optional, id of the stage of new tickets', False, False),
        ('hubspot_stages', 'States:', 'stage=state, e.g. 1=new,2=open,4=closed', False, False))),
    'zoho': ('Zoho Desk', (
        ('zoho_region', 'Region:', 'com, eu, in, com.au ...', False, True),
        ('zoho_org', 'Organization:', 'orgId of Zoho Desk', False, True),
        ('zoho_client', 'Client id:', 'id of the client of the API console', False, True),
        ('zoho_secret', 'Client secret:', 'secret of this client', True, True),
        ('zoho_refresh', 'Refresh token:', 'refresh token with the scopes of tickets', True, True),
        ('zoho_field', 'Marker field:', 'custom field for the marker', False, True),
        ('zoho_department', 'Department:', 'id of the department of new tickets', False, True),
        ('zoho_email', 'Contact e-mail:', 'e-mail of the contact of new tickets', False, True))),
    'movidesk': ('Movidesk', (
        ('movidesk_token', 'API token:', 'token of the API, never shown again', True, True),
        ('movidesk_field', 'Marker field:', 'number of the additional field for the marker', False, True),
        ('movidesk_creator', 'Creator:', 'id of the person who creates tickets', False, True),
        ('movidesk_client', 'Client:', 'optional, id of the client of new tickets', False, False))),
    'otrs': ('OTRS/Znuny/OTOBO', (
        ('otrs_url', 'Address:', 'https://yours/otrs or /znuny or /otobo', False, True),
        ('otrs_service', 'Web service:', 'name of the REST web service of the administrator', False, True),
        ('otrs_user', 'Agent:', 'dedicated agent', False, True),
        ('otrs_password', 'Password:', 'password of this agent', True, True),
        ('otrs_field', 'Marker field:', 'dynamic field for the marker', False, True),
        ('otrs_queue', 'Queue:', 'queue of new tickets', False, True),
        ('otrs_customer', 'Customer user:', 'customer user of new tickets', False, True))),
}

OPTIONS = tuple(field[0] for _, fields in DESKS.values() for field in fields)
SECRETS = tuple(field[0] for _, fields in DESKS.values() for field in fields if field[3])


def needed(platform):
    return tuple(field[0] for field in DESKS[platform][1] if field[4])


def make_adapter(conf, platform, send=None):
    from Nagstamon import itsm_desks
    value = lambda option: str(getattr(conf, option, '') or '').strip()
    makers = {
        'zendesk': lambda: itsm_desks.ZendeskAdapter(value('zendesk_url'), value('zendesk_email'),
                                                     value('zendesk_token'), send=send),
        'freshdesk': lambda: itsm_desks.FreshdeskAdapter(value('freshdesk_url'), value('freshdesk_key'),
                                                         value('freshdesk_field'), value('freshdesk_requester'),
                                                         send=send),
        'freshservice': lambda: itsm_desks.FreshserviceAdapter(value('freshservice_url'), value('freshservice_key'),
                                                               value('freshservice_field'),
                                                               value('freshservice_requester'), send=send),
        'hubspot': lambda: itsm_desks.HubSpotAdapter(value('hubspot_token'), value('hubspot_property'),
                                                     value('hubspot_pipeline'), value('hubspot_stage'),
                                                     value('hubspot_stages'), send=send),
        'zoho': lambda: itsm_desks.ZohoDeskAdapter(value('zoho_region'), value('zoho_org'), value('zoho_client'),
                                                   value('zoho_secret'), value('zoho_refresh'), value('zoho_field'),
                                                   value('zoho_department'), value('zoho_email'), send=send),
        'movidesk': lambda: itsm_desks.MovideskAdapter(value('movidesk_token'), value('movidesk_field'),
                                                       value('movidesk_creator'), value('movidesk_client'), send=send),
        'otrs': lambda: itsm_desks.OtrsAdapter(value('otrs_url'), value('otrs_service'), value('otrs_user'),
                                               value('otrs_password'), value('otrs_field'), value('otrs_queue'),
                                               value('otrs_customer'), send=send)}
    return makers[platform]()
