import React from 'react';

export interface SearchFilterBarProps {
  taluka?: string;
  bagayatOnly?: boolean;
  onSearch?: () => void;
}

export const SearchFilterBar: React.FC<SearchFilterBarProps> = ({
  taluka = '',
  bagayatOnly = true,
  onSearch,
}) => (
  <div data-testid="search-filter-bar">
    <input type="text" defaultValue={taluka} placeholder="Filter by Taluka" />
    <span>Bagayat Only: {bagayatOnly ? 'Yes' : 'No'}</span>
    <button type="button" onClick={onSearch}>
      Search
    </button>
  </div>
);
