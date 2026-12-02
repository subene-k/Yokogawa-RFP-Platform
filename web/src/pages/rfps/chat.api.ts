import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiFetch } from '@/api/client'
import type { ChatAsk, ChatInfo, ChatMessage, ChatThread } from '@/api/types'

export const chatKeys = {
  info: ['chat', 'info'] as const,
  threads: (rfpId: string, everyone: boolean) => ['chat', rfpId, 'threads', everyone] as const,
  messages: (threadId: string) => ['chat', 'thread', threadId, 'messages'] as const,
}

export const useChatInfo = () =>
  useQuery({ queryKey: chatKeys.info, queryFn: ({ signal }) => apiFetch<ChatInfo>('/chat/info', { signal }), staleTime: 60_000 })

export const useThreads = (rfpId: string, everyone: boolean, enabled = true) =>
  useQuery({
    queryKey: chatKeys.threads(rfpId, everyone),
    queryFn: ({ signal }) => apiFetch<ChatThread[]>(`/rfps/${rfpId}/chat/threads`, { signal, query: { everyone: everyone || undefined } }),
    enabled,
  })

export const useMessages = (threadId: string | null) =>
  useQuery({
    queryKey: chatKeys.messages(threadId ?? ''),
    queryFn: ({ signal }) => apiFetch<ChatMessage[]>(`/chat/threads/${threadId}/messages`, { signal }),
    enabled: !!threadId,
  })

export function useCreateThread(rfpId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => apiFetch<ChatThread>(`/rfps/${rfpId}/chat/threads`, { method: 'POST', body: {} }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['chat', rfpId, 'threads'] }),
  })
}

export function useRenameThread(rfpId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) => apiFetch<ChatThread>(`/chat/threads/${id}`, { method: 'PATCH', body: { title } }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['chat', rfpId, 'threads'] }),
  })
}

export function useDeleteThread(rfpId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => apiFetch<void>(`/chat/threads/${id}`, { method: 'DELETE' }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['chat', rfpId, 'threads'] }),
  })
}

export function useAsk(rfpId: string, threadId: string | null) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { question: string; tool?: string }) =>
      apiFetch<ChatAsk>(`/chat/threads/${threadId}/messages`, { method: 'POST', body }),
    onSuccess: (out) => {
      qc.setQueryData<ChatMessage[]>(chatKeys.messages(out.thread.id), (old) => [...(old ?? []), out.question, out.answer])
      void qc.invalidateQueries({ queryKey: ['chat', rfpId, 'threads'] })
    },
  })
}
