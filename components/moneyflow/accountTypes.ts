const accountTypes = ["Checking", "Savings", "Cash", "Credit card", "Investment"];

/**
 * Options for the account type field. Values are lowercase because that is how types
 * are stored; if they differ, the browser silently selects the first option. A stored
 * type that is not offered is added so that editing the account keeps it.
 */
export function accountTypeOptions(current?: string) {
  const options = accountTypes.map(label => ({ value: label.toLowerCase(), label }));
  if (current && !options.some(option => option.value === current.toLowerCase())) options.push({ value: current.toLowerCase(), label: current });
  return options;
}
