import { apiRequest } from './apiClient';
import type { MeResponse, ProfileResponse, ProfileUpdateRequest } from '../types/auth';

export function fetchMe(accessToken: string): Promise<MeResponse> {
  return apiRequest<MeResponse>('/api/me', {
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export function updateMyProfile(
  accessToken: string,
  payload: ProfileUpdateRequest,
): Promise<ProfileResponse> {
  return apiRequest<ProfileResponse>('/api/me/profile', {
    method: 'PATCH',
    headers: {
      Authorization: `Bearer ${accessToken}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  });
}

export function resolveUnverifiedAllergen(
  accessToken: string,
  allergen: string,
): Promise<ProfileResponse> {
  return apiRequest<ProfileResponse>('/api/me/profile/unverified-allergens/resolve', {
    method: 'POST',
    headers: { Authorization: `Bearer ${accessToken}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({ allergens: [allergen] }),
  });
}
