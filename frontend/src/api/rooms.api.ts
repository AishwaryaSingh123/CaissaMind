import { safeFetch } from './client';
import type { Room, CreateRoomRequest, JoinRoomRequest } from '../types/room.types';

async function requireRoom<T extends object>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const result = await safeFetch<T>(endpoint, options);
  if ('error' in result && result.error) throw new Error(result.message || 'Room request failed.');
  return result as T;
}

export function createRoom(request: CreateRoomRequest): Promise<Room> {
  return requireRoom<Room>('/api/rooms', { method: 'POST', body: JSON.stringify(request) });
}

export function joinRoom(request: JoinRoomRequest): Promise<Room> {
  return requireRoom<Room>('/api/rooms/join', { method: 'POST', body: JSON.stringify(request) });
}

export function getRoomByCode(code: string): Promise<Room> {
  return requireRoom<Room>(`/api/rooms/code/${encodeURIComponent(code)}`);
}
