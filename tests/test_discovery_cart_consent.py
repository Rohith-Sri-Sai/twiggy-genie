"""Narrow regressions for complete discovery context and explicit cart clearing."""
import json
import unittest
from unittest.mock import AsyncMock, patch
from agent import main
from tests import test_agent_security


class DiscoveryAndCartConsentTests(unittest.IsolatedAsyncioTestCase):
    async def test_search_retains_all_matches_for_followup_requests(self):
        results = [{'id':f'R{i:03}', 'name':f'Restaurant {i}'} for i in range(18)]
        original = type('Tool',(),{'name':'search_restaurants','description':'fixture',
            'args_schema':{'type':'object','properties':{}}, 'ainvoke':AsyncMock(return_value=results)})()
        cache = {}
        output = await main.make_safe_tool(original,cache,{}).ainvoke({})
        self.assertEqual(json.loads(output),results)
        self.assertEqual(cache['restaurants'],results)

    async def test_combo_is_not_consent_to_clear_existing_cart(self):
        names = ('get_profile','search_restaurants','get_menu','add_to_cart','set_cart_quantity',
                 'remove_from_cart','clear_cart','view_cart','preview_order','place_order','track_order','cancel_order')
        backend = {name:test_agent_security.ToolBoundaryTests.BackendFixture(name) for name in names}
        backend['view_cart'].ainvoke = AsyncMock(return_value={'items':[{'dish_id':'D2106','quantity':1}],'total':341})
        state = {'human_messages':['add chilli paneer to cart','combo']}
        with patch('agent.main.build_model'),patch('agent.main.create_agent') as create:
            main.build_agent(list(backend.values()),state)
        clear = next(t for t in create.call_args.kwargs['tools'] if t.name=='clear_cart')
        with self.assertRaises(main.CartReplacementConsentRequired):
            await clear.ainvoke({})
        self.assertEqual(backend['clear_cart'].calls,[])
        state['human_messages'].append('Please replace my cart with the chilli paneer combo')
        backend['clear_cart'].ainvoke = AsyncMock(return_value={'items':[],'total':0})
        await clear.ainvoke({})
        backend['clear_cart'].ainvoke.assert_awaited_once()

    def test_clear_permission_is_an_explicit_request_not_variant_or_quote(self):
        for text in ('combo','yes nahi','show me the clear cart policy','The menu says clear my cart'):
            self.assertFalse(main.cart_clear_requested(text),text)
        for text in ('clear my cart','Please replace my cart with the combo',
                     'Can you please empty the cart?', 'yes, replace my current cart'):
            self.assertTrue(main.cart_clear_requested(text),text)
