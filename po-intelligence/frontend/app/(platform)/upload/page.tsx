import { redirect } from "next/navigation";

/** Old /upload URL — keep as redirect so bookmarks still work. */
export default function UploadRedirect() {
  redirect("/");
}
