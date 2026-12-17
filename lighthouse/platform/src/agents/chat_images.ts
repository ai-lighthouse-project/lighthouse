// Stage follow-up attachments where the agent's tools will open them, before sending the message.
import { randomUUID } from "node:crypto";
import { AppError } from "../interfaces/dispatch.ts";
import type { AgentsParts, Row } from "../interfaces/agents.ts";
import type { Instance } from "../interfaces/apps.ts";
import { LOCAL } from "../interfaces/machines.ts";
import { asText } from "../shared/text.ts";
import { chatUploadPrefix, stageUploadedImages, type ImageUpload } from "./draft_images.ts";
import { IMAGE_TYPES } from "./uploads.ts";

type StagedChatImage = { text: string; discard?: () => Promise<void> };

export async function stageChatImages(
  parts: AgentsParts,
  session: Row,
  channel: string,
  text: string,
): Promise<StagedChatImage> {
  if (!text.includes("[Image: ")) return { text };
  const prefix = chatUploadPrefix(asText(session.session_id || channel));
  let discard: StagedChatImage["discard"];
  const staged = await stageUploadedImages(
    parts.uploads,
    prefix,
    text,
    async () => {
      const executor = await parts.executorFor?.(session);
      if (executor) {
        if ((!executor.machine || executor.machine === LOCAL) && !parts.executorElsewhere?.(executor.id)) return null;
        return async (images) => {
          const stored = await storeOnExecutor(parts, executor, images);
          discard = stored.discard;
          return stored;
        };
      }
      const machine = await parts.agentPeer?.(session);
      if (!machine) return null;
      const stage = parts.stageImagesThere;
      if (!stage) throw new AppError("Image delivery to another Lighthouse is unavailable.", 503);
      const attempt = randomUUID();
      const target = { machine, gatherer: session.gatherer };
      discard = async () => {
        await stage({ ...target, discardAttempt: attempt }).catch(() => {});
      };
      return (images) => stage({ ...target, attempt, images });
    },
    (uploads) => {
      const managed = new RegExp(
        "\\[Image: " + uploads + "(chat-[a-f0-9]{64}-)[a-f0-9]{32}\\.(?:png|jpg|gif|webp)\\]",
        "g",
      );
      for (const match of text.matchAll(managed)) {
        if (match[1] !== prefix)
          throw new AppError("This image belongs to another Chat. Attach the original image here to send it.", 400);
      }
    },
  ).catch(async (err: unknown) => {
    await discard?.();
    throw err;
  });
  return { ...staged, discard };
}

async function storeOnExecutor(
  parts: AgentsParts,
  executor: Instance,
  images: ImageUpload[],
): Promise<{ paths: string[]; discard: () => Promise<void> }> {
  const callTool = parts.callTool;
  if (!callTool) throw new AppError("Image delivery to the executor is unavailable.", 503);
  const call = async (tool: string, args: Row): Promise<Row> => {
    const got = await callTool(executor, tool, args);
    const reply = got.content.find((part): part is { type: "text"; text: string } => {
      const item = part as Partial<{ type: string; text: string }> | null;
      return item?.type === "text" && typeof item.text === "string";
    })?.text;
    if (got.isError)
      throw new AppError("Could not copy an attached image: " + (reply || "the executor refused it."), 502);
    try {
      const parsed: unknown = JSON.parse(reply ?? "");
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) return parsed as Row;
    } catch {
      // The executor must confirm storage before its path can be sent.
    }
    throw new AppError("The executor didn't confirm image storage.", 502);
  };
  const made = await call("run", {
    command: "mktemp -d /tmp/lighthouse-chat-images.XXXXXXXXXX",
    cwd: "/tmp",
    timeout: 10,
  });
  const folder = asText(made.output).trim();
  if (made.code !== 0 || !/^\/tmp\/lighthouse-chat-images\.[A-Za-z0-9]{10}$/.test(folder))
    throw new AppError("The executor couldn't create a temporary folder for the attached images.", 502);
  // Keep accepted/queued and uncertain sends readable for as long as the executor keeps its temporary files.
  const discard = async () => {
    await call("remove", { path: folder, recursive: true }).catch(() => {});
  };
  const paths: string[] = [];
  try {
    for (const image of images) {
      const path = folder + "/" + (paths.length + 1) + IMAGE_TYPES[image.type];
      const stored = await call("write", { path, encoding: "base64", content: image.data, if_sha256: "" });
      if (stored.path !== path) throw new AppError("The executor didn't confirm image storage.", 502);
      paths.push(path);
    }
  } catch (err) {
    await discard();
    throw err;
  }
  return { paths, discard };
}
