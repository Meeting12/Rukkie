import { act, renderHook, waitFor } from '@testing-library/react';
import axios from 'axios';
import { beforeEach, expect, it, vi } from 'vitest';
import { getCSRFToken } from '@/lib/api';
import { AuthProvider, useAuth } from './AuthContext';

vi.mock('axios', () => ({ default: { get: vi.fn(), post: vi.fn() } }));
vi.mock('@/lib/api', () => ({ getCSRFToken: vi.fn() }));

beforeEach(() => {
  vi.resetAllMocks();
});

it('bootstraps a missing CSRF cookie before sending the login request', async () => {
  vi.mocked(axios.get).mockResolvedValue({ data: { is_authenticated: false } });
  vi.mocked(getCSRFToken).mockReturnValueOnce(null).mockReturnValue('test-csrf-value');
  vi.mocked(axios.post).mockResolvedValue({ data: { ok: true, username: 'customer' } });
  const { result } = renderHook(useAuth, { wrapper: AuthProvider });
  await waitFor(() => expect(result.current.loading).toBe(false));

  await act(async () => {
    expect(await result.current.login('customer', 'test-password')).toBe(true);
  });

  expect(axios.get).toHaveBeenCalledTimes(2);
  expect(axios.post).toHaveBeenCalledWith('/api/auth/login/', { username: 'customer', password: 'test-password' }, {
    withCredentials: true,
    headers: { 'X-CSRFToken': 'test-csrf-value' },
  });
  expect(result.current.isAuthenticated).toBe(true);
});

it('keeps the user signed in until logout is confirmed by Django', async () => {
  vi.mocked(axios.get).mockResolvedValue({ data: { is_authenticated: true, username: 'customer' } });
  vi.mocked(getCSRFToken).mockReturnValue('test-csrf-value');
  vi.mocked(axios.post)
    .mockRejectedValueOnce(new Error('Network unavailable'))
    .mockResolvedValueOnce({ data: { ok: true } });
  const { result } = renderHook(useAuth, { wrapper: AuthProvider });
  await waitFor(() => expect(result.current.isAuthenticated).toBe(true));

  await act(async () => { expect(await result.current.logout()).toBe(false); });
  expect(result.current.isAuthenticated).toBe(true);

  await act(async () => { expect(await result.current.logout()).toBe(true); });
  expect(result.current.isAuthenticated).toBe(false);
});
