export interface Membership {
  organization_id: number;
  organization_name: string | null;
  role: string;
}

export interface User {
  id: number;
  username: string;
  full_name: string;
  university_id: string | null;
  platform_role: 'Admin' | 'Student';
  is_active: boolean;
  memberships: Membership[];
}

export interface EventItem {
  id: number;
  title: string;
  description: string;
  host_organization_id: number;
  host_organization_name: string | null;
  category_id: number;
  category_name: string | null;
  venue_id: number;
  venue_name: string | null;
  venue_capacity: number | null;
  start_time: string;
  end_time: string;
  registration_deadline: string;
  capacity: number;
  confirmed_count: number;
  held_count: number;
  waitlist_count: number;
  seats_available: number;
  status: string;
  version: number;
  created_by: number;
  cohosts?: {
    organization_id: number;
    organization_name?: string | null;
    status: string;
  }[];
  team: {
    id: number;
    user_id: number;
    full_name: string | null;
    username: string | null;
    role: string;
    contribution_verified: boolean;
  }[];
}

export interface RegistrationItem {
  id: number;
  event_id: number;
  event_title: string | null;
  event_start_time: string | null;
  event_status: string | null;
  venue_name: string | null;
  status: string;
  registered_at: string;
  qr_token: string | null;
  pending_offer: {
    offer_id: number;
    expires_at: string;
  } | null;
}

export interface NotificationItem {
  id: number;
  type: string;
  title: string;
  message: string;
  read_at: string | null;
  created_at: string;
}

export interface PassportEntry {
  id: number;
  event_id: number;
  event_title: string | null;
  event_date: string | null;
  category_name: string | null;
  organization_name: string | null;
  participation_type: string;
  verification_status: string;
  verification_code: string;
  recorded_at: string;
}
