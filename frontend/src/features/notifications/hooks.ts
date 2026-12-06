import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../../lib/http";
import { fetchNotifications, markNotificationRead, notificationKeys } from "./api";
import type { NotificationPage } from "./api";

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
