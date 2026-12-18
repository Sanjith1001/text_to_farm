import { createApi, fetchBaseQuery } from "@reduxjs/toolkit/query/react";
import type { FormDefs, LlmProvider, Pond, Reading } from "../../types";

export interface ProviderInfo {
  id: LlmProvider;
  label: string;
  router_model: string;
  responder_model: string;
  configured: boolean;
}

export const agentApi = createApi({
  reducerPath: "agentApi",
  baseQuery: fetchBaseQuery({ baseUrl: "/api" }),
  tagTypes: ["Readings", "Me"],
  endpoints: (builder) => ({
    getPonds: builder.query<Pond[], void>({ query: () => "/ponds" }),
    getForms: builder.query<FormDefs, void>({ query: () => "/forms" }),
    getReadings: builder.query<Reading[], void>({ query: () => "/readings", providesTags: ["Readings"] }),
    getMe: builder.query<{ id: number; name: string; last_pond: { name: string; location: string } | null }, void>({
      query: () => "/me",
      providesTags: ["Me"],
    }),
    getProviders: builder.query<{ default: LlmProvider; providers: ProviderInfo[] }, void>({
      query: () => "/providers",
    }),
    updateReading: builder.mutation<
      Reading & { warning: string | null },
      { form: string; id: number; value: number; pond: string; time_slot?: string | null; depth?: string | null }
    >({
      query: ({ form, id, ...body }) => ({
        url: `/readings/${encodeURIComponent(form)}/${id}`,
        method: "PATCH",
        body,
      }),
      invalidatesTags: ["Readings"],
    }),
  }),
});

export const {
  useGetPondsQuery,
  useGetFormsQuery,
  useGetReadingsQuery,
  useGetMeQuery,
  useGetProvidersQuery,
  useUpdateReadingMutation,
} = agentApi;
