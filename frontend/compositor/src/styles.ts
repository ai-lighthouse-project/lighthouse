// THE PAGE'S STYLES, every one, in the order they cascade -- as page.html had them, then as each feature's module brought
// its own as the page's script loaded them (the apps' panels' and the work area's first, the slots' and the apps'
// contributions' last): one place, so that how the modules import one another never moves a rule. app/start.ts imports
// it before any module.
import "./features/apps/apps.css";
import "./features/layout/place.css";
import "@lighthouse/tokens/theme.css";
import "@lighthouse/tokens/working.css";
import "./core/page/base.css";
import "./features/layout/page.css";
import "./features/layout/panes.css";
import "./features/layout/menus.css";
import "./features/layout/top.css";
import "./features/apps/app-panes.css";
import "./features/notify/notify.css";
import "./features/layout/slots.css";
import "./features/contributions/contributions.css";
import "./features/update/update.css";
