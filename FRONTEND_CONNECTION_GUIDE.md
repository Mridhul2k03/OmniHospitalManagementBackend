# Omni Hospitality Management Operating System (HMOS)
## Frontend-to-Backend Integration & Connection Guide

> [!NOTE]
> All hostnames, tenant codes, tokens, and JSON examples below are **illustrative documentation examples** — do not hardcode sample tenant IDs or fake metrics in application UI code.

**Target Architecture:** React 19 / TypeScript / Vite / Tailwin
d CSS / Axios / TanStack Query  
**Backend Architecture:** Python 3.12+ / Django 6.x / Django REST Framework / Gunicorn (WSGI) / Django Channels (Redis) / Celery  
**Standard Base API URL:** `/api/v1/` (OpenAPI Schema: `/api/schema/`, Swagger UI: `/api/schema/swagger-ui/`, ReDoc: `/api/schema/redoc/`)  
**WebSocket Gateway:** `ws://<host>/ws/` (or `wss://<host>/ws/` in production)  
**Tenant & Property Scoping:** `X-Tenant-ID` (Organization UUID or code), `X-Property-ID` (Property UUID), and `X-Correlation-ID` request headers.  

---

## 1. Environment & Network Configuration

### 1.1 Vite Environment Variables (`.env`)
Create or update `.env` in the root of `OmniHospitalManagementFrontend`:

```ini
# Base API URL (proxied locally through Vite to avoid CORS issues)
VITE_API_BASE_URL=/api/v1

# Direct Backend URL (for production or absolute references)
VITE_BACKEND_URL=http://127.0.0.1:8000

# WebSocket Gateway
VITE_WS_GATEWAY_URL=ws://127.0.0.1:8000/ws/

# Optional: pre-fill organization code only if single-tenant branded deploy (leave blank for multi-tenant SaaS)
VITE_DEFAULT_TENANT_ID=
```

---

### 1.2 Vite Proxy Configuration (`vite.config.ts`)
Configure Vite's reverse proxy so all `/api/v1` requests and `/ws/` WebSockets are smoothly forwarded to Django on port `8000`:

```typescript
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api/v1': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        secure: false,
        ws: false,
      },
      '/ws': {
        target: 'ws://127.0.0.1:8000',
        ws: true,
        changeOrigin: true,
      },
    },
  },
});
```

---

## 2. Core API Client Setup (`src/api/client/axios.ts`)

The Django backend enforces:
1. **Dual-Mode Authentication:** HttpOnly cookies (`access_token`, `refresh_token`) + optional `Authorization: Bearer <token>`, plus `X-CSRFToken` double-submit validation (`GET /api/v1/auth/csrf/`) for cookie-authenticated unsafe methods (`POST`/`PUT`/`PATCH`/`DELETE`).
2. **Multi-Tenancy & Property Scoping:** Validated `X-Tenant-ID` and optional `X-Property-ID` headers (`X-Correlation-ID` echoed in `meta.request_id`).
3. **Standard Response & Error Envelopes:** Paginated ViewSets return `{ success: true, data: [...], results: [...], meta: { count, total_pages, current_page, page_size, next, previous, request_id } }`; errors return `{ success: false, error: { code, message, details }, meta: { request_id, timestamp } }`. Operational `/api/v1/` list views return JSON arrays directly for backward compatibility.

```typescript
import axios, { AxiosError, InternalAxiosRequestConfig } from 'axios';

function readCookie(name: string): string | null {
  const match = document.cookie.match(new RegExp(`(^| )${name}=([^;]+)`));
  return match ? decodeURIComponent(match[2]) : null;
}

export const apiClient = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api/v1',
  withCredentials: true, // CRITICAL: Sends HttpOnly JWT cookies & CSRF cookie
  headers: {
    'Content-Type': 'application/json',
    'Accept': 'application/json',
  },
});

// Request Interceptor: Attach Tenant, Property, CSRF, Correlation & Bearer headers
apiClient.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const activeTenantId = localStorage.getItem('omni_active_tenant_id') || import.meta.env.VITE_DEFAULT_TENANT_ID;
    if (activeTenantId) {
      config.headers.set('X-Tenant-ID', activeTenantId);
    }

    const activePropertyId = localStorage.getItem('omni_active_property_id');
    if (activePropertyId) {
      config.headers.set('X-Property-ID', activePropertyId);
    }

    if (!config.headers.has('X-Correlation-ID') && typeof crypto !== 'undefined' && crypto.randomUUID) {
      config.headers.set('X-Correlation-ID', crypto.randomUUID());
    }

    const method = (config.method || 'GET').toUpperCase();
    if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
      const csrfToken = readCookie('csrftoken');
      if (csrfToken) {
        config.headers.set('X-CSRFToken', csrfToken);
      }
    }

    const token = localStorage.getItem('omni_access_token');
    if (token && !config.headers.has('Authorization')) {
      config.headers.set('Authorization', `Bearer ${token}`);
    }

    return config;
  },
  (error) => Promise.reject(error)
);

// Response Interceptor: Preserve Paginated Meta / Unwrap Envelopes / Refresh on 401
apiClient.interceptors.response.use(
  (response) => {
    if (response.config.responseType === 'blob') {
      return response.data;
    }
    const body = response.data;
    if (body && body.success === true && body.meta && Array.isArray(body.results)) {
      return body; // Keep full pagination metadata (count, total_pages, current_page)
    }
    if (body && body.success !== undefined && body.data !== undefined) {
      return body.data;
    }
    return body;
  },
  async (error: AxiosError) => {
    const originalRequest = error.config as InternalAxiosRequestConfig & { _retry?: boolean };

    if (
      error.response?.status === 401 &&
      !originalRequest._retry &&
      !originalRequest.url?.includes('/auth/login/') &&
      !originalRequest.url?.includes('/auth/refresh/')
    ) {
      originalRequest._retry = true;
      try {
        const refresh = localStorage.getItem('omni_refresh_token');
        await axios.post('/api/v1/auth/refresh/', refresh ? { refresh } : {}, { withCredentials: true });
        return apiClient(originalRequest);
      } catch (refreshErr) {
        localStorage.removeItem('omni_access_token');
        localStorage.removeItem('omni_refresh_token');
        if (window.location.pathname !== '/auth/login') {
          window.location.href = '/auth/login';
        }
      }
    }

    return Promise.reject(error.response?.data || { success: false, error: { code: 'NETWORK_ERROR', message: error.message } });
  }
);
```

### 2.1 Auth, OTP Registration, Tenant/Property Switching & Permissions (`src/api/endpoints/auth.api.ts`)

```typescript
export const authApi = {
  initCsrf: () => apiClient.get('/auth/csrf/'),
  login: (email: string, password: string) => apiClient.post('/auth/login/', { email, password }),
  logout: () => apiClient.post('/auth/logout/', {}),
  getMe: () => apiClient.get('/auth/me/'),
  getPermissions: () => apiClient.get('/auth/permissions/'),
  switchTenant: (tenantId: string) => apiClient.post('/auth/switch-tenant/', { tenant_id: tenantId }),
  switchProperty: (propertyId: string) => apiClient.post('/auth/switch-property/', { property_id: propertyId }),
  sendOtp: (target: string, channel: 'email' | 'phone', purpose: 'register' | 'reset_password' = 'register') =>
    apiClient.post('/auth/send-otp/', { target, channel, purpose }),
  verifyOtp: (target: string, otp: string, purpose: 'register' | 'reset_password' = 'register') =>
    apiClient.post('/auth/verify-otp/', { target, otp, purpose }),
  registerWithOtp: (payload: {
    verification_token: string;
    email?: string;
    phone?: string;
    password: string;
    organization_name: string;
    first_name: string;
    last_name: string;
  }) => apiClient.post('/auth/register/', payload),
};
```

---

## 3. Real-Time WebSockets & Event Recovery Client (`src/hooks/useWebSocket.ts`)

Connects using `access_token` HttpOnly cookie (browser default when proxied via `/ws/`) or `Sec-WebSocket-Protocol: bearer.<jwt>`, subscribes to authorized property channels, acknowledges deliveries, and replays missed events on reconnect via `GET /api/v1/events/replay/`:

```typescript
import { useEffect, useRef, useState, useCallback } from 'react';

export interface OutboxEnvelope<T = any> {
  channel: string;
  payload: {
    eventId?: string;
    eventVersion?: number;
    sequenceNumber?: number;
    event?: string;
    status?: string;
    data?: T;
  };
}

export function useHotelWebSocket(propertyId?: string, channels: string[] = ['property', 'kot', 'room_status', 'housekeeping']) {
  const [isConnected, setIsConnected] = useState(false);
  const [lastMessage, setLastMessage] = useState<OutboxEnvelope | null>(null);
  const lastSeqRef = useRef<number>(0);
  const wsRef = useRef<WebSocket | null>(null);

  const connect = useCallback(() => {
    const wsUrl = import.meta.env.VITE_WS_GATEWAY_URL || 'ws://127.0.0.1:8000/ws/';
    const token = localStorage.getItem('omni_access_token');
    const ws = token ? new WebSocket(wsUrl, [`bearer.${token}`]) : new WebSocket(wsUrl);
    wsRef.current = ws;

    ws.onopen = () => {
      setIsConnected(true);
      if (propertyId) {
        channels.forEach((ch) => {
          ws.send(JSON.stringify({ action: 'subscribe', channel: `${ch}_${propertyId}` }));
        });
      }
      if (lastSeqRef.current > 0) {
        ws.send(JSON.stringify({ action: 'replay', channel: 'all', since: lastSeqRef.current, propertyId }));
      }
    };

    ws.onmessage = (event) => {
      try {
        const frame: OutboxEnvelope = JSON.parse(event.data);
        setLastMessage(frame);
        if (frame.payload?.sequenceNumber) {
          lastSeqRef.current = Math.max(lastSeqRef.current, frame.payload.sequenceNumber);
        }
        if (frame.payload?.eventId && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ action: 'ack', eventId: frame.payload.eventId }));
        }
      } catch (err) {
        console.error('Failed to parse WS frame:', err);
      }
    };

    ws.onclose = () => {
      setIsConnected(false);
      setTimeout(connect, 3000);
    };

    ws.onerror = () => ws.close();
  }, [propertyId, channels.join(',')]);

  useEffect(() => {
    connect();
    return () => wsRef.current?.close();
  }, [connect]);

  return { isConnected, lastMessage };
}
```

---

## 4. Bridging Gaps: Module-by-Module API Client Code

Below are the exact TypeScript API files and functions required to connect all modules that were previously partially connected or disconnected.

### Module 5: Front Desk Walk-In & Digital Check-In (`src/api/endpoints/reservations.api.ts`)

```typescript
import { apiClient } from '../client/axios';

export interface WalkInBookingPayload {
  guest: {
    firstName: string;
    lastName: string;
    email: string;
    phone: string;
  };
  roomId: string;
  checkInDate: string; // YYYY-MM-DD
  checkOutDate: string; // YYYY-MM-DD
  channel: 'walk_in' | 'direct';
  autoCheckIn?: boolean;
}

export interface DigitalCheckInPayload {
  confirmationCode: string;
  firstName?: string;
  lastName?: string;
  idType?: string;
  idNumber?: string;
  signatureBase64: string;
}

export const reservationsApi = {
  // Master Manifest
  getReservations: (params?: Record<string, any>) => 
    apiClient.get('/reservations/', { params }),

  // Walk-in booking creation (Bridges FrontDeskHub & ReservationsHub buttons)
  createWalkInBooking: (payload: WalkInBookingPayload) => 
    apiClient.post('/reservations/', payload),

  // Front Desk physical Check-In
  checkInGuest: (id: string, payload: { assignedRoomId?: string; keyCardsCount?: number; notes?: string }) => 
    apiClient.post(`/reservations/${id}/check-in/`, payload),

  // Front Desk departure Check-Out
  checkOutGuest: (id: string, payload?: { settlementMethod?: string; notes?: string }) => 
    apiClient.post(`/reservations/${id}/check-out/`, payload),

  // Digital Contactless Check-In (Bridges 4-step wizard)
  submitDigitalCheckIn: (payload: DigitalCheckInPayload) => 
    apiClient.post('/reservations/digital-check-in/', payload),

  // Quick queues
  getTodayArrivals: () => apiClient.get('/reservations/today-arrivals/'),
  getTodayDepartures: () => apiClient.get('/reservations/today-departures/'),
  getInHouseGuests: () => apiClient.get('/reservations/in-house/'),
};
```

---

### Module 6: Master Folios, Cashiering & GL Export (`src/api/endpoints/folios.api.ts`)

```typescript
import { apiClient } from '../client/axios';

export const foliosApi = {
  getFolios: (params?: { roomNumber?: string; status?: string; search?: string }) => 
    apiClient.get('/folios/', { params }),

  getFolioDetails: (id: string) => 
    apiClient.get(`/folios/${id}/`),

  postCharge: (id: string, charge: { department: string; description: string; amount: number; referenceNumber?: string }) => 
    apiClient.post(`/folios/${id}/charges/`, charge),

  voidCharge: (id: string, chargeId: string, reason: string) => 
    apiClient.post(`/folios/${id}/charges/${chargeId}/void/`, { reason }),

  settlePayment: (id: string, payment: { amount: number; paymentMethod: string; transactionReference?: string }) => 
    apiClient.post(`/folios/${id}/payments/`, payment),

  // Tax Invoice PDF streaming
  downloadInvoicePdf: async (id: string, filename = `Folio-${id}.pdf`) => {
    const blob = await apiClient.get(`/folios/${id}/invoice-pdf/`, { responseType: 'blob' });
    const url = window.URL.createObjectURL(new Blob([blob as any], { type: 'application/pdf' }));
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', filename);
    document.body.appendChild(link);
    link.click();
    link.remove();
  },

  // Daily Night Audit ledger closing
  runNightAudit: () => 
    apiClient.post('/folios/night-audit/'),

  // General Ledger CSV Export (Bridges FinanceHub "Export GL CSV" button)
  exportGeneralLedgerCsv: async () => {
    const blob = await apiClient.get('/finance/gl-export/', { responseType: 'blob' });
    const url = window.URL.createObjectURL(new Blob([blob as any], { type: 'text/csv' }));
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', `GL-Export-${new Date().toISOString().split('T')[0]}.csv`);
    document.body.appendChild(link);
    link.click();
    link.remove();
  },
};
```

---

### Module 7: Dining POS & Kitchen Display System (`src/api/endpoints/dining.api.ts` & `kot.api.ts`)

```typescript
import { apiClient } from '../client/axios';

// Dining POS
export const diningApi = {
  getTables: () => apiClient.get('/dining/tables/'),
  getMenu: () => apiClient.get('/dining/menu/'),

  // Firing orders to KDS
  fireKOTOrder: (payload: {
    tableNumber: string;
    roomNumber?: string;
    serverName?: string;
    items: Array<{ menuItemId?: string; name: string; quantity: number; specialInstructions?: string; station: string }>;
  }) => apiClient.post('/dining/orders/kot/', payload),

  // Room folio charge posting
  postDiningToRoomFolio: (payload: { roomNumber: string; amount: number; tip?: number; orderNumber: string }) => 
    apiClient.post('/dining/orders/folio/', payload),
};

// Kitchen Display System (KDS)
export const kotApi = {
  getActiveTickets: (params?: { status?: string; station?: string }) => 
    apiClient.get('/kot/orders/', { params }),

  advanceTicketStatus: (id: string, status: 'preparing' | 'ready' | 'served' | 'cancelled') => 
    apiClient.patch(`/kot/orders/${id}/status/`, { status }),

  bumpItemStatus: (ticketId: string, itemId: string, status: string) => 
    apiClient.patch(`/kot/orders/${ticketId}/items/${itemId}/status/`, { status }),
};
```

---

### Module 8: Housekeeping Lost & Found Bridge (`src/api/endpoints/housekeeping.api.ts`)

```typescript
import { apiClient } from '../client/axios';

export const housekeepingApi = {
  getTurnoverTasks: (params?: Record<string, any>) => 
    apiClient.get('/housekeeping/tasks/', { params }),

  updateTaskStatus: (id: string, payload: { status: string; checklist?: any[] }) => 
    apiClient.patch(`/housekeeping/tasks/${id}/`, payload),

  getLostAndFoundItems: () => 
    apiClient.get('/housekeeping/lost-found/'),

  // Bridges registering found items into custody vault
  registerFoundItem: (payload: { itemDescription: string; category?: string; foundLocation: string; foundBy: string }) => 
    apiClient.post('/housekeeping/lost-found/', payload),

  // Bridges releasing custody item to verified owner
  claimFoundItem: (id: string, payload: { claimantName: string; verifiedBy: string }) => 
    apiClient.post(`/housekeeping/lost-found/${id}/claim/`, payload),
};
```

---

### Module 14: Events & Banquet BEO Master Folio (`src/api/endpoints/operations.api.ts`)

```typescript
import { apiClient } from '../client/axios';

export const operationsApi = {
  // Venues & Events
  getVenues: () => apiClient.get('/events/venues/'),
  getEvents: () => apiClient.get('/events/'),

  // Bridges Master Folio modal displaying real BEO charges
  getEventBEOFolio: (eventId: string) => 
    apiClient.get(`/events/${eventId}/folio/`),

  // OTA Channel Mappings bridge
  getChannelMappings: (channelId: string) => 
    apiClient.get(`/channels/${channelId}/mappings/`),

  saveChannelMapping: (channelId: string, payload: { pmsRoomTypeId: string; otaRoomCode: string; rateMultiplier?: number }) => 
    apiClient.post(`/channels/${channelId}/mappings/`, payload),

  // Inventory PO history
  getPurchaseOrders: () => apiClient.get('/inventory/po/'),
};
```

---

### Module 16: Dynamic AI Pricing Engine (`src/api/endpoints/pricing.api.ts`)

Replaces the local React `useState` pricing calculations in `DynamicPricingHub.tsx` with backend persistence:

```typescript
import { apiClient } from '../client/axios';

export interface PricingRule {
  id: string;
  roomTypeName: string;
  baseRate: number;
  calculatedRate: number;
  demandBand: 'low' | 'normal' | 'high' | 'surge';
  occupancyPace: string;
  isManualOverride: boolean;
  manualOverrideRate: number | null;
}

export const dynamicPricingApi = {
  // Lists active automated rate rules
  getRules: () => 
    apiClient.get<any, PricingRule[]>('/pricing/rules/'),

  // Real-time demand bands & surge recommendations
  getDemandBands: () => 
    apiClient.get('/pricing/demand-bands/'),

  // Enforces authorized rate override
  setRateOverride: (payload: { roomTypeId?: string; ruleId?: string; overrideRate: number; reason?: string }) => 
    apiClient.post('/pricing/overrides/', payload),

  // Revokes override back to automated algorithm
  revokeOverride: (ruleId: string) => 
    apiClient.delete(`/pricing/rules/${ruleId}/overrides/`),
};
```

---

### Module 18: Corporate Executive Dashboard (`src/api/endpoints/executive.api.ts`)

Connects the live corporate metrics in `ExecutiveDashboard.tsx`:

```typescript
import { apiClient } from '../client/axios';

export const executiveApi = {
  getKPIs: (period: 'today' | 'week' | 'month' | 'quarter' | 'year' = 'month') => 
    apiClient.get('/executive/kpis/', { params: { period } }),

  getPropertyComparison: () => 
    apiClient.get('/executive/property-comparison/'),

  getOccupancyTrends: (months: number = 6) => 
    apiClient.get('/executive/occupancy-trend/', { params: { months } }),

  getRevenueMix: () => 
    apiClient.get('/executive/revenue-mix/'),

  // Generates and downloads the certified Executive Board Pack PDF
  exportBoardPackPdf: async () => {
    const blob = await apiClient.get('/executive/export-board-pack/', { responseType: 'blob' });
    const url = window.URL.createObjectURL(new Blob([blob as any], { type: 'application/pdf' }));
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', `Executive-Board-Pack-${new Date().toISOString().split('T')[0]}.pdf`);
    document.body.appendChild(link);
    link.click();
    link.remove();
  },
};
```

---

### Module 19: Shareholder Portal (`src/api/endpoints/shareholder.api.ts`)

```typescript
import { apiClient } from '../client/axios';

export const shareholderApi = {
  // Shareholder equity profile
  getProfile: () => 
    apiClient.get('/shareholder/profile/'),

  // Dividends history
  getDividends: () => 
    apiClient.get('/shareholder/dividends/'),

  // Dividend voucher PDF download
  downloadVoucherPdf: async (dividendId: string) => {
    const blob = await apiClient.get(`/shareholder/dividends/${dividendId}/voucher-pdf/`, { responseType: 'blob' });
    const url = window.URL.createObjectURL(new Blob([blob as any], { type: 'application/pdf' }));
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', `Dividend-Voucher-${dividendId}.pdf`);
    document.body.appendChild(link);
    link.click();
    link.remove();
  },

  // SEC / certified filings list
  getFinancialFilings: () => 
    apiClient.get('/shareholder/financials/'),

  // Certified filing download
  downloadFilingPdf: async (filingId: string, filename: string) => {
    const blob = await apiClient.get(`/shareholder/financials/${filingId}/download/`, { responseType: 'blob' });
    const url = window.URL.createObjectURL(new Blob([blob as any], { type: 'application/pdf' }));
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', filename);
    document.body.appendChild(link);
    link.click();
    link.remove();
  },

  // Appraised physical hotel assets
  getAppraisedAssets: () => 
    apiClient.get('/shareholder/assets/'),
};
```

---

### Module 21: Loyalty, Guest CRM & Reputation (`src/api/endpoints/loyalty.api.ts`)

Bridges all features of `LoyaltyHub.tsx`:

```typescript
import { apiClient } from '../client/axios';

export const loyaltyApi = {
  // Member tiers summary (Silver, Gold, Platinum counts, NPS)
  getTierSummary: () => 
    apiClient.get('/loyalty/tiers/'),

  // Loyalty members ledger
  getMembers: () => 
    apiClient.get('/loyalty/members/'),

  // Verified guest reviews & sentiment
  getGuestReviews: () => 
    apiClient.get('/loyalty/reviews/'),

  // Respond to guest review
  respondToReview: (reviewId: string, responseText: string) => 
    apiClient.post(`/loyalty/${reviewId}/respond/`, { responseText }),

  // Create promo campaign
  createPromoCampaign: (payload: { name: string; promoCode: string; discountPercentage: number }) => 
    apiClient.post('/loyalty/campaigns/', payload),
};
```

---

### Module 22: Property Policies & Settings (`src/api/endpoints/properties.api.ts`)

```typescript
import { apiClient } from '../client/axios';

export const propertiesApi = {
  getProperties: () => apiClient.get('/properties/'),

  // Fetch operational policies & tax configuration
  getPolicies: (propertyId: string) => 
    apiClient.get(`/properties/${propertyId}/policies/`),

  // Persists policies from SettingsHub.tsx
  updatePolicies: (propertyId: string, policies: {
    checkInTime?: string;
    checkOutTime?: string;
    stateTaxRate?: number;
    cityUnitFee?: number;
    name?: string;
    phone?: string;
    email?: string;
  }) => apiClient.patch(`/properties/${propertyId}/policies/`, policies),
};
```

---

## 5. UI Integration Checklist & Verification

See [API Standardization & Frontend Contracts](docs/api/API_STANDARDIZATION_AND_FRONTEND_CONTRACTS.md) and `schema.yml` for the complete endpoint inventory, permission scopes, and payload contracts.

| Step | Action | Verification |
|---|---|---|
| **1** | Start Django backend (`python manage.py runserver` or `gunicorn config.wsgi:application --bind 0.0.0.0:8000`) | `GET /api/v1/health/` and `/api/schema/` return `200 OK`. |
| **2** | Initialize CSRF & authenticate (`GET /api/v1/auth/csrf/`, `POST /api/v1/auth/login/`) | Sets HttpOnly cookies and returns `roles`, `permissions`, `enabled_modules`, and `allowed_routes`. |
| **3** | Fetch effective RBAC & subscription state (`GET /api/v1/auth/permissions/`) | Gate frontend navigation and buttons strictly using `enabled_modules` and `resource_matrix` (backend still enforces default-deny). |
| **4** | Multi-property switching (`POST /api/v1/auth/switch-property/`) | Persists `omni_active_property_id` and attaches `X-Property-ID` on requests. |
| **5** | Dynamic Pricing (`/api/v1/pricing/effective-rates/` & `/rules/`) | Shows live occupancy pace from real room records and deterministic override/priority resolution. |
| **6** | Loyalty Hub (`/api/v1/loyalty/tiers/`, `/members/`, `/reviews/`) | Handles empty states (`hasData: false`) and real DB aggregations cleanly. |
| **7** | Executive & Shareholder (`/api/v1/executive/kpis/`, `/shareholder/assets/`) | Metrics reflect authorized DB records only; shareholders see authorized assets, own dividends, and certified filings only. |
| **8** | Real-Time KDS & Ops (`/ws/` + `GET /api/v1/events/replay/`) | Authenticated WebSocket subscribes to `{domain}_{propertyId}`, acks events, and replays missed events cleanly on reconnect. |
