export class BaseApiClient {
  protected async request<T>(path: string, init?: RequestInit): Promise<T> {
    const res = await fetch(path, init);
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    return (await res.json()) as T;
  }

  protected handleError(err: unknown): never {
    throw err instanceof Error ? err : new Error(String(err));
  }
}

export class SearchApiClient extends BaseApiClient {
  async searchParcels(query: Record<string, unknown>): Promise<unknown> {
    try {
      return await this.request('/api/search', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(query),
      });
    } catch (err) {
      return this.handleError(err);
    }
  }
}
