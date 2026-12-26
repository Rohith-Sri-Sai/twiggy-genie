"""Narrow customer-facing order output checks; no live provider calls."""
import unittest
from unittest.mock import AsyncMock, patch
from agent import main
from tests import test_agent_security


class OrderUXTests(unittest.IsolatedAsyncioTestCase):
    def test_polite_cart_edits_do_not_request_checkout(self):
        for text in ('Could you add one dosa?', 'Can you please add one dosa?',
                     'remove the dosa', 'Please make that two', 'clear my cart'):
            with self.subTest(text=text):
                self.assertTrue(main.cart_edit_only(text))
        self.assertFalse(main.cart_edit_only('Add one dosa and checkout'))

    async def test_preview_and_placement_hide_transport_fields(self):
        preview = {'confirmation_id':'private-confirmation', 'expires_at':'2099-01-01T00:00:00Z',
            'delivery_address':'Demo Road Bengaluru', 'items':[{'name':'Mysore Masala Dosa',
                'quantity':1,'line_total':343}], 'total':343, 'within_budget':True}
        text = main.format_order_preview(preview)
        for value in ('Mysore Masala Dosa', '343', 'Demo Road Bengaluru', 'Nothing has been placed'):
            self.assertIn(value,text)
        self.assertNotIn('private-confirmation',text)
        self.assertNotIn('expires_at',text)
        state = {'confirmation_id':'private-confirmation','approvals_received':0,'awaiting_confirmation':True}
        tool = AsyncMock()
        tool.ainvoke.return_value = {'order_id':'order-fixture','status':'placed','total':343,
                                    'delivery_address':'Demo Road Bengaluru'}
        placed = await main.handle_order_approval(state,tool,'yes')
        self.assertIn('Order placed',placed)
        self.assertIn('343',placed)
        self.assertNotIn('"order_id"',placed)
        self.assertEqual(state['last_order_id'],'order-fixture')

    async def test_add_to_cart_cannot_silently_start_checkout(self):
        names = ('get_profile','search_restaurants','get_menu','add_to_cart','set_cart_quantity',
                 'remove_from_cart','clear_cart','view_cart','preview_order','place_order','track_order','cancel_order')
        backend = {name: test_agent_security.ToolBoundaryTests.BackendFixture(name) for name in names}
        state = {'profile_snapshot':{'address':'Demo Road Bengaluru'},
                 'human_messages':['add mysore masala dosa to my cart']}
        with patch('agent.main.build_model'),patch('agent.main.create_agent') as create:
            main.build_agent(list(backend.values()),state)
        tools = {tool.name:tool for tool in create.call_args.kwargs['tools']}
        result = await tools['preview_order'].ainvoke({'delivery_address':'Demo Road Bengaluru'})
        self.assertEqual(backend['preview_order'].calls,[])
        self.assertIn('checkout',result.lower())
        state['human_messages'] = ['checkout please']
        await tools['preview_order'].ainvoke({'delivery_address':'Demo Road Bengaluru'})
        self.assertEqual(len(backend['preview_order'].calls),1)
