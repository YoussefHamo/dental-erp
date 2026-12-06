import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError } from "../../lib/http";
import * as api from "./api";
import type { Appointment, BookingSource, DaySchedule, SlotBody, Status } from "./types";

export const usePatientAppointments = (patient: number, enabled: boolean) =>
  useQuery({ queryKey: ["patient-appointments", patient], queryFn: () => api.fetchPatientAppointments(patient), enabled, retry: false });

export function useSchedule(
  branch: number | undefined,
  day: string,
  counter?: string | null,
  enabled = true,
) {
  return useQuery<DaySchedule, ApiError>({
    queryKey: api.scheduleKey(branch ?? 0, day, counter),
    queryFn: () => api.fetchSchedule(branch as number, day, counter),
    enabled: branch !== undefined && enabled,
    refetchInterval: 60_000,
  });
}

function useRefresh() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: ["schedule"] });
}

export const useBook = () => {
  const refresh = useRefresh();
  return useMutation<Appointment, ApiError, SlotBody & { patient: number; reason: string; notes?: string; source?: BookingSource }>({
    mutationFn: api.createAppointment, onSettled: refresh,
  });
};

/** Moves are optimistic: the block jumps at once and snaps back if the server says no. */
export function useMove(branch: number, day: string, counter?: string | null) {
  const qc = useQueryClient();
  const key = api.scheduleKey(branch, day, counter);
  return useMutation<Appointment, ApiError, { id: number } & Partial<SlotBody>, { prev?: DaySchedule }>({
    mutationFn: ({ id, ...body }) => api.updateAppointment(id, body),
    onMutate: async ({ id, doctor, start, end }) => {
      await qc.cancelQueries({ queryKey: key });
      const prev = qc.getQueryData<DaySchedule>(key);
      if (prev) {
        qc.setQueryData<DaySchedule>(key, {
          ...prev,
          appointments: prev.appointments.map((a) => {
            if (a.id !== id) return a;
            const d = prev.doctors.find((x) => x.id === doctor);
            return {
              ...a,
              start: start ?? a.start,
              end: end ?? a.end,
              doctor: d ? { id: d.id, full_name: d.full_name } : a.doctor,
            };
          }),
        });
      }
      return { prev };
    },
    onError: (_e, _v, ctx) => ctx?.prev && qc.setQueryData(key, ctx.prev),
    onSettled: () => qc.invalidateQueries({ queryKey: ["schedule"] }),
  });
}

export const useStatus = () => {
  const refresh = useRefresh();
  return useMutation<Appointment, ApiError, { id: number; status: Status }>({
    mutationFn: ({ id, status }) => api.setStatus(id, status), onSettled: refresh,
  });
};
export const usePostpone = () => {
  const refresh = useRefresh();
  return useMutation<unknown, ApiError, { id: number; start: string; end: string; doctor?: number }>({
    mutationFn: ({ id, ...b }) => api.postponeAppointment(id, b), onSettled: refresh,
  });
};
export const useAddWaiting = () => {
  const refresh = useRefresh();
  return useMutation<unknown, ApiError, { patient: number; date: string; note?: string }>({
    mutationFn: api.addWaiting, onSettled: refresh,
  });
};
export const useRemoveWaiting = () => {
  const refresh = useRefresh();
  return useMutation<void, ApiError, number>({ mutationFn: api.removeWaiting, onSettled: refresh });
};
export const usePromote = () => {
  const refresh = useRefresh();
  return useMutation<Appointment, ApiError, { id: number } & SlotBody & { reason?: string }>({
    mutationFn: ({ id, ...b }) => api.promoteWaiting(id, b), onSettled: refresh,
  });
};
