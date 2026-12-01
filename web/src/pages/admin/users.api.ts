import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/api/client'
import type { Domain, Page, PermissionMatrix, Role, User, UserCreate, UserUpdate } from '@/api/types'

export const usersKeys = {
  list: (q: string, page: number, pageSize: number) => ['users', 'list', { q, page, pageSize }] as const,
  all: ['users'] as const,
  roles: ['roles'] as const,
  domains: ['domains'] as const,
  permissions: ['permissions'] as const,
}

export function useUsers(q: string, page: number, pageSize: number) {
  return useQuery({
    queryKey: usersKeys.list(q, page, pageSize),
    queryFn: ({ signal }) => apiFetch<Page<User>>('/users', { query: { q, page, pageSize }, signal }),
    placeholderData: keepPreviousData,
  })
}

export const useRoles = () => useQuery({ queryKey: usersKeys.roles, queryFn: () => apiFetch<Role[]>('/roles') })
export const useDomains = () => useQuery({ queryKey: usersKeys.domains, queryFn: () => apiFetch<Domain[]>('/domains') })
export const usePermissions = () =>
  useQuery({ queryKey: usersKeys.permissions, queryFn: () => apiFetch<PermissionMatrix>('/permissions') })

export function useCreateUser() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: UserCreate) => apiFetch<User>('/users', { method: 'POST', body }),
    onSuccess: () => qc.invalidateQueries({ queryKey: usersKeys.all }),
  })
}

export function useUpdateUser() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (args: { user: User; patch: UserUpdate; domainCodes?: string[] }) => {
      let updated = args.user
      if (Object.keys(args.patch).length) {
        updated = await apiFetch<User>(`/users/${args.user.id}`, { method: 'PATCH', body: args.patch, ifMatch: args.user.version })
      }
      if (args.domainCodes) {
        updated = await apiFetch<User>(`/users/${args.user.id}/domains`, { method: 'PUT', body: { domainCodes: args.domainCodes } })
      }
      return updated
    },
    onSettled: () => qc.invalidateQueries({ queryKey: usersKeys.all }),
  })
}

export function useSetPermission() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { role: string; permission: string; enabled: boolean }) =>
      apiFetch<PermissionMatrix>('/permissions', { method: 'PUT', body }),
    onSuccess: (data) => {
      qc.setQueryData(usersKeys.permissions, data)
      // The current user's own permissions may have changed.
      void qc.invalidateQueries({ queryKey: ['auth', 'me'] })
    },
  })
}
