// Before the first message: the actor waves hello and shows anything still waiting to reach it.
import { Fragment } from "react";
import { Greeting } from "@lighthouse/ui/stage/Stage";
import { useChat } from "./context";
import { Pending, Unsent, waiting } from "./Pending";

export function Hello() {
  const { feed, host } = useChat();
  const { info, session, writable, held } = feed;
  const w = waiting(feed);
  // its line (avatar_hello: one of its avatar's in avatars/hello.toml, the same for it always -- avatars.py's), a
  // haiku's lines each on its own
  const says = writable && !held && session.status !== "starting" && info.avatar ? info.avatar_hello : null;
  const parts = says ? String(says).split("\n") : [];
  return (
    <>
      {w ? (
        <div className="fl-turn">
          <Pending w={w} />
        </div>
      ) : null}
      {feed.view?.unsent?.length || feed.view?.native_only ? (
        <div className="fl-turn">
          <Unsent />
        </div>
      ) : null}
      <div className="fl-hello">
        <Greeting info={info} mode={host.avatarMode()} />
        {w ? null : says ? (
          <div className={"fl-say" + (parts.length > 1 ? " verse" : "")}>
            {parts.map((part, k) => (
              <Fragment key={k}>
                {k ? <br /> : null}
                {part}
              </Fragment>
            ))}
          </div>
        ) : (
          <div>
            {session.status === "starting"
              ? "Starting the agent…"
              : writable && !held
                ? "No messages yet. Write one below."
                : "No messages yet."}
          </div>
        )}
      </div>
    </>
  );
}
