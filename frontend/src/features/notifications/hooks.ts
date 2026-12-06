import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../../lib/http";
import { fetchNotifications, markAllNotificationsRead, markNotificationRead } from "./api";
import { notificationKeys, type NotificationPage } from "./notice";

/** The caller's own notices, newest page first, older pages on demand through `next_cursor`.
 *  The sixty-second poll is the net; the live signal is the fast path. */
export function useNotifications(enabled = true) {
  return useInfiniteQuery<NotificationPage, ApiError>({
    queryKey: notificationKeys.all,
    queryFn: ({ pageParam }) => fetchNotifications(pageParam as string | undefined),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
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

/** Mark every unread notice read, in one request. It used to walk the rendered ids one by one,
 *  which marked the page rather than the account and left the header count standing. A failure
 *  keeps the button live and reaches the screen: a click that did half its job must not look
 *  like one that did all of it. */
export function useMarkAllNotificationsRead() {
  const qc = useQueryClient();
  return useMutation<{ marked: number }, ApiError, void>({
    mutationFn: markAllNotificationsRead,
    onSuccess: () => qc.invalidateQueries({ queryKey: notificationKeys.all }),
  });
}
