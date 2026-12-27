import { expect, it } from 'vitest';
import { initialPortions } from './recommendationPortions';

it('resets each new result set to the requested portions, even for repeated dishes', () => {
  const results = [{ dish_id: 'A' }, { dish_id: 'B' }];
  expect(initialPortions(results, 3)).toEqual({ A: 3, B: 3 });
  expect(initialPortions(results.slice(0, 1), 1)).toEqual({ A: 1 });
});

it('requires an explicit selection for groups and invalid counts', () => {
  for (const count of [null, 0, 51, 1.5, '3']) {
    expect(initialPortions([{ dish_id: 'A' }], count)).toEqual({});
  }
  expect(initialPortions([{ dish_id: 'A' }], undefined)).toEqual({ A: 1 });
});
