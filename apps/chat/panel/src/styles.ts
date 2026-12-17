// The pane's styles, as the page had them (its styles.ts's sheets, those the agent pane draws with), in the same order,
// after the theme's colours (@lighthouse/tokens); then the frame's own (frame/frame.css: the pane taking the whole frame).
import "@lighthouse/tokens/theme.css";
import "@lighthouse/tokens/working.css";
import "./frame/base.css";
import "./frame/layout.css";
import "./frame/panes.css";
import "./transcript/transcript.css";
import "./frame/list.css";
import "./chat/chat.css";
import "./chat/artifacts/artifacts.css";
import "./terminal/terminal.css";
import "./frame/top.css";
import "./chat/files-view.css";
import "./frame/frame.css";
import "./chat/style.css";
