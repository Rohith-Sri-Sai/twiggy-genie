import asyncio
import unittest
from mcp_server.server import mcp


class McpSchemaTests(unittest.TestCase):
    def test_profile_accepts_an_eval_user_without_a_saved_address(self):
        from app.api.auth import profile
        from app.models import User
        from jsonschema import validate
        user = User(diet='veg', allergens=[], city='Bengaluru', budget=500)
        tool = mcp._tool_manager.get_tool('get_profile')
        for address in (None, 'RGIPT Bengaluru Main Road'):
            user.address = address
            _, structured = tool.fn_metadata.convert_result(profile(user))
            validate(structured, tool.output_schema)
            self.assertEqual(structured['address'], address)

    def test_both_placement_variants_match_the_published_schema(self):
        from datetime import datetime, timezone
        from jsonschema import validate
        tool = mcp._tool_manager.get_tool('place_order')
        variants = [
            {'total': 2058, 'delivery_address': 'QA address', 'message': 'Ask again',
             'confirmation_id': 'qa-confirmation', 'expires_at': datetime.now(timezone.utc),
             'additional_confirmation_required': True},
            {'total': 343, 'delivery_address': 'QA address', 'message': 'Placed',
             'order_id': 'qa-order', 'status': 'placed'},
        ]
        for payload in variants:
            _, structured = tool.fn_metadata.convert_result(payload)
            validate(structured, tool.output_schema)

    def test_remote_transport_uses_explicit_hosts_without_disabling_protection(self):
        import os
        from unittest.mock import patch
        from mcp_server.config import transport_security
        with patch.dict(os.environ, {'MCP_ALLOWED_HOSTS': 'Twiggy.Example.com,mcp:8001',
                                    'MCP_ALLOWED_ORIGINS': 'https://twiggy.example.com'}):
            settings = transport_security()
        self.assertTrue(settings.enable_dns_rebinding_protection)
        self.assertIn('twiggy.example.com', settings.allowed_hosts)
        self.assertNotIn('*', settings.allowed_hosts)

    def test_commerce_tools_publish_field_level_output_schemas(self):
        tools = {tool.name: tool for tool in asyncio.run(mcp.list_tools())}
        for name, field in {'view_cart': 'total', 'add_to_cart': 'items',
                            'preview_order': 'confirmation_id', 'place_order': 'order_id',
                            'track_order': 'status', 'cancel_order': 'status',
                            'get_menu': 'dishes', 'get_profile': 'allergens'}.items():
            with self.subTest(tool=name):
                schema = tools[name].outputSchema or {}
                self.assertIn(field, schema.get('properties', {}))
        search = tools['search_restaurants'].outputSchema
        self.assertTrue(any('eligible_dish_count' in value.get('properties', {})
                            for value in search.get('$defs', {}).values()))


if __name__ == '__main__':
    unittest.main()
