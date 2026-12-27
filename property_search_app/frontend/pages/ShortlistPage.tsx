import React from 'react';
import { SearchFilterBar } from '../components/SearchFilterBar';
import { ShortlistCardGrid } from '../components/ShortlistCardGrid';

export const ShortlistPage: React.FC = () => (
  <main data-testid="shortlist-page">
    <h1>Ranked Farmland Shortlist</h1>
    <SearchFilterBar />
    <ShortlistCardGrid items={[]} />
  </main>
);
