import { redirect } from "next/navigation";
import { NETCITY_BUILD } from "@/lib/build-id";

/** Send everyone to /play so a stuck Safari cache of `/` cannot keep the old shell. */
export default function Home() {
  redirect(`/play?b=${NETCITY_BUILD}`);
}
