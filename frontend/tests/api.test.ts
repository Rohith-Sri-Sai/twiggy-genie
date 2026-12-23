import test from 'node:test';
import assert from 'node:assert/strict';
import { isDishEligible, type Dish } from '../lib/api';

const dish = { id: 'D0001', name: 'Example', veg_type: 'veg', jain_friendly: false,
  allergens: [], price: 100, prep_minutes: 10, rating: 4 } satisfies Dish;

test('menu eligibility uses the backend eligible_for_user field', () => {
  assert.equal(isDishEligible({ ...dish, eligible_for_user: false }), false);
  assert.equal(isDishEligible({ ...dish, eligible_for_user: true }), true);
  assert.equal(isDishEligible(dish), false);
});

test('an explicit ineligibility response wins over a legacy true field', () => {
  assert.equal(isDishEligible({ ...dish, eligible: true, eligible_for_user: false }), false);
});
