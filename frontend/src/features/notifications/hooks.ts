import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../../lib/http";
import { fetchNotifications, markNotificationRead } from "./api";
import { notificationKeys, type NotificationPage } from "./notice";

/** The caller's own notices. The sixty-second poll is the net; the live signal is the fast path. */
export function useNotifications(enabled = true) {
  return useQuery<NotificationPage, ApiError>({
    queryKey: notificationKeys.all,
    queryFn: fetchNotifications,
    enabled,
    refetchInterval: 60_000,
    retry: false,
  });
}

export function useMarkNotificationRead() {
  const qc = useQueryClient();
  return useMutation<{ id: number; read_at: string | null }, ApiError, number>({
    mutationFn: markNotificationRead,
    onSuccess: () => qc.invalidateQueries({ queryKey: notificationKeys.all }),
  });
}

/** Mark every unread notice read. There is one endpoint per notice, so this walks the unread ids
 *  in order and refetches once at the end, whether or not they all went through. */
export function useMarkAllNotificationsRead() {
  const qc = useQueryClient();
  return useMutation<void, ApiError, number[]>({
    mutationFn: async (ids) => {
      for (const id of ids) await markNotificationRead(id);
    },
    onSettled: () => qc.invalidateQueries({ queryKey: notificationKeys.all }),
  });
}
