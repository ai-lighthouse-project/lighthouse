import { imageTag, uploadImage } from "@lighthouse/ui/message-images";
import { lighthouse } from "../core/features";
import { parse } from "../core/model/keys";

export { imageTag };

export const upload = (file: File, actor: string): Promise<string> =>
  uploadImage(file, (data, options) => lighthouse.system.agents.upload(data, { ...options, channel: parse(actor).id }));
