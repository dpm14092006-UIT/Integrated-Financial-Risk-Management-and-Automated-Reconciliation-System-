import { cookies } from "next/headers";
import { NextResponse } from "next/server";

export async function POST() {
  cookies().set({
    name: "psp_token",
    value: "",
    httpOnly: true,
    secure: process.env.COOKIE_SECURE === "true",
    sameSite: "lax",
    maxAge: 0,
    path: "/",
  });
  return NextResponse.json({ status: "ok" });
}
