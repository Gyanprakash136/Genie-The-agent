import { useQuery } from '@tanstack/react-query';

import { fetchBackendHealth } from '../services/healthService';

export function useBackendHealth() {
  return useQuery({
    queryKey: ['backend-health'],
    queryFn: fetchBackendHealth,
    retry: false,
    refetchOnWindowFocus: false,
  });
}
