import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";

export function useRepositories() {
  return useQuery({
    queryKey: ["repositories"],
    queryFn: api.listRepositories,
  });
}

export function useRepository(repositoryId?: string) {
  return useQuery({
    queryKey: ["repository", repositoryId],
    queryFn: () => api.getRepository(repositoryId!),
    enabled: Boolean(repositoryId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "processing" || status === "pending" ? 2000 : false;
    },
  });
}
