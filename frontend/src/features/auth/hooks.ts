import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../../lib/http";
import { authKeys, fetchCsrf, fetchMe, postLogin, postLogout } from "./api";
import type { LoginValues } from "./schema";
import type { Me } from "./types";

/** Current session. A 401 means "signed out", which is data, not an error. */
export function useMe() {
  return useQuery<Me | null, ApiError>({
    queryKey: authKeys.me(),
    queryFn: async () => {
      try {
        return await fetchMe();
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    staleTime: 60_000,
    retry: false,
    refetchOnWindowFocus: false,
  });
}

/** Sets the CSRF cookie, then logs in. Server data is never optimistic here. */
export function useLogin() {
  const qc = useQueryClient();
  return useMutation<Me, ApiError, LoginValues>({
    mutationFn: async (values) => {
      await fetchCsrf();
      return postLogin(values);
    },
    onSuccess: (me) => {
      qc.setQueryData(authKeys.me(), me);
    },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation<void, ApiError>({
    mutationFn: postLogout,
    onSuccess: () => {
      qc.setQueryData(authKeys.me(), null);
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "auth" });
    },
  });
}
