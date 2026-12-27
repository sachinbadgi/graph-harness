import React from 'react';

export interface ParcelConfiguratorFormProps {
  budgetLakhs?: number;
  minAcres?: number;
  maxAcres?: number;
  onSave?: () => void;
}

export const ParcelConfiguratorForm: React.FC<ParcelConfiguratorFormProps> = ({
  budgetLakhs = 50,
  minAcres = 1,
  maxAcres = 2,
  onSave,
}) => (
  <form
    data-testid="parcel-configurator-form"
    onSubmit={(e) => {
      e.preventDefault();
      onSave?.();
    }}
  >
    <label>
      Budget (Lakhs): <input type="number" defaultValue={budgetLakhs} />
    </label>
    <label>
      Acres: {minAcres}–{maxAcres}
    </label>
    <button type="submit">Save Configuration</button>
  </form>
);
