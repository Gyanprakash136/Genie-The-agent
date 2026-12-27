export function initialPortions(results: { dish_id: string }[], quantity: unknown) {
  const count = quantity === undefined ? 1 : quantity;
  if (typeof count !== 'number' || !Number.isInteger(count) || count < 1 || count > 50) {
    return {};
  }
  return Object.fromEntries(results.map(({ dish_id }) => [dish_id, count]));
}
