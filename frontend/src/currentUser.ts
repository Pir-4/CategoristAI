import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "./api";

/** The signed-in User, from the current-user endpoint: the header and `/` share it. */
export function useCurrentUser() {
  return useQuery({
    queryKey: ["users", "me"],
    queryFn: () => unwrap(api.GET("/api/v1/users/me")),
    // A failure here is a 401 or a bug: retrying only delays the message.
    retry: false,
  });
}
