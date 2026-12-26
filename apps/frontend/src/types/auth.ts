export type DietType = 'veg' | 'jain' | 'eggetarian' | 'nonveg';

export interface ProfileResponse {
  user_id: string;
  diet: DietType;
  restricted_allergens: string[];
  unverified_allergens: string[];
  default_budget_paise: number | null;
  city: string;
  version: number;
  profile_completed: boolean;
  updated_at: string;
}

export interface MeResponse {
  user_id: string;
  account_type: 'registered' | 'evaluation';
  account_status: 'active' | 'suspended' | 'deleted';
  role: string;
  credential_type: string;
  scopes: string[];
  profile_completed: boolean;
  profile: ProfileResponse | null;
}

export interface ProfileUpdateRequest {
  diet: DietType;
  restricted_allergens: string[];
  default_budget_paise: number | null;
  city: string;
}
