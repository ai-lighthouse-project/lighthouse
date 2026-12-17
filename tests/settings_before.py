"""The home's settings as they were before step 21 (written by main's code at 9eacadaf: ag's home's template, ag's
command's [cli] section and a group's gatherer.toml), and each case of tests/test_settings_files.py as step 21's
one-time home move rewrites it (lighthouse-switch/home-move/move.py's `rewrite_config`, `rewrite_group`: no migration
code is in Lighthouse -- these are its output, kept as data; LIGHTHOUSE_HOME_MOVE naming move.py has the test check them
against it). Data alone: nothing here is read but by the tests."""

#: ag's home's config.toml as ag made it (ag/ag_harness/home's TEMPLATE).
OLD_TEMPLATE = '''# This home's settings, by who reads them:
#   [policies], [pollers]   the context manager: which policies and pollers are
#                           available, the policy a new gatherer gets, the LLM
#                           the policies call
#   [cli]                   ag, the command line: how it launches each harness
#                           (added by ag the first time it runs)
#   [platform]             a platform that runs on this home, if any: its own
#                           settings, as its documentation says (ag reads none)
#
# The policies and pollers below are a CATALOG -- what is AVAILABLE, not what
# runs. What a gatherer runs is its own gatherers/<name>/gatherer.toml, made when
# the gatherer is first seen:
#   - its policy: `ag --gatherer NAME --policy P` (or `ag home new NAME
#     --policy P`), else [policies] default -- fixed once the gatherer has been
#     read with it;
#   - its pollers: `--poller X ...`, else [pollers] default -- edit
#     gatherer.toml to change them at any time.
# Policies and pollers are chosen apart and know nothing of each other: any
# pair runs so long as every event type the pollers output is one of the
# policy's (ag refuses a run otherwise).
# `ag home list` shows the catalog as it resolves; `ag home show NAME` a gatherer.

# ================================================================ policies

[policies]
default = "proactive_context_manager"   # the policy a new gatherer gets when none is named

# The LLM the policies call. `model` is a coding agent on its own login,
# claude-code/<model> or codex/<model>, or any other "provider/model" through LiteLLM,
# e.g. "gemini/gemini-3.8-flash". `api_base` and `key_env` are for LiteLLM only; without
# `key_env`, the key is the provider's own variable, e.g. GEMINI_API_KEY.
[policies.llm]
model = ""                              # required: no default (AG_LLM_MODEL)
# api_base = "http://127.0.0.1:4011/v1" # a LiteLLM proxy, or any OpenAI-compatible endpoint (AG_LLM_URL)
# key_env = "LITELLM_KEY"               # the variable holding the key (AG_LLM_KEY)

# ---------------------------------------------------------------- available policies
# Every policy a gatherer may run.

# Earlier history as sections, built in the background; file-change notices; the user's
# requests to the other channels, shown during a task.
[policies.available.proactive_context_manager]
class = "ag.ag_policies.proactive_context_manager:ProactiveContextManager"

# A variant: the same class, other options. Its budgets must add up to less than its
# max_context_tokens; the rest is headroom before the next build.
# [policies.available.pcm_small]
# class = "ag.ag_policies.proactive_context_manager:ProactiveContextManager"
# [policies.available.pcm_small.options]
# max_context_tokens = 100000
# all_task_tokens = 30000
# parallel_index_tokens = 15000
# keep_temporal_relevant_tokens = 7500
# keep_task_relevant_tokens = 7500
# keep_previous_task_tokens = 7500
# keep_so_far_tokens = 7500
# keep_pinned_tokens = 5000

# Your own: a Policy subclass (or a factory) in plugins/mine.py, built with whichever of
# format=, llm=, options= it takes.
# [policies.available.mine]
# file = "mine.py"
# class = "MyPolicy"
# options = {}

# ================================================================ pollers

[pollers]
default = ["file_changes"]              # the pollers a new gatherer gets, whatever its policy

# ---------------------------------------------------------------- available pollers
# Every poller a gatherer may list: where its events come from outside the conversation.

# The files a conversation names that changed on disk, as environment_update events: since step 20 the file activity
# app's context source (files_changed), on in every gatherer whose `pollers` lists any -- a name, nothing is built.
[pollers.available.file_changes]
'''

#: ag's own [cli] section, every harness Lighthouse has, as ag added it (ag/cli/config.py's `template`).
OLD_CLI_TEMPLATE = '''
# ================================================================ cli
# ag, the command line: how `ag <harness>` launches each harness. Added by ag
# with the defaults written out; edit freely.

# The gatherer every run files into ("." for one per harness session); `ag --gatherer NAME`
# (or `--gatherer .`) overrides it for one run.
[cli]
gatherer = "default"

# The harnesses ag can run: each section a harness's settings, over its class's
# defaults (a built-in harness's class is found by its name). A harness of your
# own is a section naming its class, `class = "file.py:Class"` (a Harness
# subclass, the file relative to this folder), and its settings. Before a run ag
# checks that the event types the adaptor and the gatherer's pollers output are
# all among the policy's, and refuses to run otherwise.

[cli.harnesses.claude]
command  = ["claude"]       # the Claude Code to run
upstream = ""               # where its API calls go ("": ANTHROPIC_BASE_URL as set, else Anthropic's)
port     = 4113             # the first port a hook server tries
log_dir  = ""               # if set, each request the hook changed, before and after
trace_root = ""             # if set, every model call there: the request as the model got it, and its answer
system_messages = ""        # "keep" / "user" for every request ("": chosen by each request's model)
env      = {}               # extra environment for Claude Code (and nothing else)
permission_hook = true      # its permission prompts reported to the platform as they are asked

[cli.harnesses.codex]
command  = ["codex"]        # the command that runs the harness
provider = ""               # the model provider to hook ("": the one codex would use)
port     = 4013             # the first port a hook server tries
log_dir  = ""               # if set, each request the hook changed, before and after
env      = {}               # extra environment for this harness only

[cli.harnesses.antigravity]
command  = ["agy"]          # Antigravity's CLI, run on its Gemini API route (needs GEMINI_API_KEY)
port     = 4213             # the first port a hook server tries
env      = {}               # extra environment for agy (and nothing else)

[cli.harnesses.pi]
command  = ["pi"]           # the pi to run
env      = {}               # extra environment for pi

[cli.harnesses.opencode]
command  = ["opencode"]     # the opencode to run
env      = {}               # extra environment for opencode
'''

#: A group's gatherer.toml as ag wrote it (its policy, pollers, an option).
OLD_GROUP_AS_WRITTEN = '''# The gatherer g: its policy (fixed once it has been read), and its
# pollers (change them any time). Made from ~/.ag/config.toml.
policy = "proactive_context_manager"
pollers = ["file_changes"]

[options]
# this gatherer's overrides of the policy's options
min_context_tokens = 7
'''

#: Each config.toml case (test_settings_files' CONFIGS) as the home move rewrites it: None, no file; bytes, as written.
MOVED_CONFIGS: dict = {
    'home': '''# This home's settings, by who reads them:
#   [policies], [pollers]   the context manager: which policies and pollers are
#                           available, the policy a new gatherer gets, the LLM
#                           the policies call
#   [cli]                   ag, the command line: how it launches each harness
#                           (added by ag the first time it runs)
#   [platform]             a platform that runs on this home, if any: its own
#                           settings, as its documentation says (ag reads none)
#
# The policies and pollers below are a CATALOG -- what is AVAILABLE, not what
# runs. What a gatherer runs is its own gatherers/<name>/gatherer.toml, made when
# the gatherer is first seen:
#   - its policy: `ag --gatherer NAME --policy P` (or `ag home new NAME
#     --policy P`), else [policies] default -- fixed once the gatherer has been
#     read with it;
#   - its pollers: `--poller X ...`, else [pollers] default -- edit
#     gatherer.toml to change them at any time.
# Policies and pollers are chosen apart and know nothing of each other: any
# pair runs so long as every event type the pollers output is one of the
# policy's (ag refuses a run otherwise).
# `ag home list` shows the catalog as it resolves; `ag home show NAME` a gatherer.

# ================================================================ policies

[context]
policy = "proactive_context_manager"   # the policy a new gatherer gets when none is named

# The LLM the policies call. `model` is a coding agent on its own login,
# claude-code/<model> or codex/<model>, or any other "provider/model" through LiteLLM,
# e.g. "gemini/gemini-3.8-flash". `api_base` and `key_env` are for LiteLLM only; without
# `key_env`, the key is the provider's own variable, e.g. GEMINI_API_KEY.
[context.model]
model = "gemini/gemini-3.8-flash"
api_base = "http://127.0.0.1:4011/v1/responses"
key_env = "THE_KEY"
claude_command = "claude"                              # required: no default (LIGHTHOUSE_LLM_MODEL)
# api_base = "http://127.0.0.1:4011/v1" # a LiteLLM proxy, or any OpenAI-compatible endpoint (LIGHTHOUSE_LLM_URL)
# key_env = "LITELLM_KEY"               # the variable holding the key (LIGHTHOUSE_LLM_KEY)

# ---------------------------------------------------------------- available policies
# Every policy a gatherer may run.

# Earlier history as sections, built in the background; file-change notices; the user's
# requests to the other channels, shown during a task.

# A variant: the same class, other options. Its budgets must add up to less than its
# max_context_tokens; the rest is headroom before the next build.
# [policies.available.pcm_small]
# class = "lighthouse.agents.context.policies.proactive_context_manager:ProactiveContextManager"
# [policies.available.pcm_small.options]
# max_context_tokens = 100000
# all_task_tokens = 30000
# parallel_index_tokens = 15000
# keep_temporal_relevant_tokens = 7500
# keep_task_relevant_tokens = 7500
# keep_previous_task_tokens = 7500
# keep_so_far_tokens = 7500
# keep_pinned_tokens = 5000

# Your own: a Policy subclass (or a factory) in plugins/mine.py, built with whichever of
# format=, llm=, options= it takes.
# [policies.available.mine]
# file = "mine.py"
# class = "MyPolicy"
# options = {}

# ================================================================ pollers

[start]
group = "default"

# The harnesses ag can run: each section a harness's settings, over its class's
# defaults (a built-in harness's class is found by its name). A harness of your
# own is a section naming its class, `class = "file.py:Class"` (a Harness
# subclass, the file relative to this folder), and its settings. Before a run ag
# checks that the event types the adaptor and the gatherer's pollers output are
# all among the policy's, and refuses to run otherwise.

[harnesses.claude]
command  = ["claude"]       # the Claude Code to run
upstream = ""               # where its API calls go ("": ANTHROPIC_BASE_URL as set, else Anthropic's)
port     = 4113             # the first port a hook server tries
log_dir  = ""               # if set, each request the hook changed, before and after
trace_root = ""             # if set, every model call there: the request as the model got it, and its answer
system_messages = ""        # "keep" / "user" for every request ("": chosen by each request's model)
env      = {}               # extra environment for Claude Code (and nothing else)
permission_hook = true      # its permission prompts reported to the platform as they are asked

[harnesses.codex]
command  = ["codex"]        # the command that runs the harness
provider = ""               # the model provider to hook ("": the one codex would use)
port     = 4013             # the first port a hook server tries
log_dir  = ""               # if set, each request the hook changed, before and after
env      = {}               # extra environment for this harness only

[harnesses.antigravity]
command  = ["agy"]          # Antigravity's CLI, run on its Gemini API route (needs GEMINI_API_KEY)
port     = 4213             # the first port a hook server tries
env      = {}               # extra environment for agy (and nothing else)

[harnesses.pi]
command  = ["pi"]           # the pi to run
env      = {}               # extra environment for pi

[harnesses.opencode]
command  = ["opencode"]     # the opencode to run
env      = {}               # extra environment for opencode

[harnesses.mine]
class = "plugins/mine.py:Mine"
command = "mine"
env = { MINE_KEY = "x" }

[agents]
chat = "headless"
trust_folders = false
unread = 1

[mystery]
what = "no one reads it"

[groups]
context_sources = ["file_activity"]   # the context sources a new group has on (were [pollers] default)
''',
    'empty': '''
[groups]
context_sources = []   # a new group's context sources (there was no [pollers])
''',
    'not TOML': '''[policies
default = = 1

[groups]
context_sources = []   # a new group's context sources (there was no [pollers])
''',
    'not UTF-8': b'[platform]\nchat = "\xff\xfe"\n',
    'the template alone': '''# This home's settings, by who reads them:
#   [policies], [pollers]   the context manager: which policies and pollers are
#                           available, the policy a new gatherer gets, the LLM
#                           the policies call
#   [cli]                   ag, the command line: how it launches each harness
#                           (added by ag the first time it runs)
#   [platform]             a platform that runs on this home, if any: its own
#                           settings, as its documentation says (ag reads none)
#
# The policies and pollers below are a CATALOG -- what is AVAILABLE, not what
# runs. What a gatherer runs is its own gatherers/<name>/gatherer.toml, made when
# the gatherer is first seen:
#   - its policy: `ag --gatherer NAME --policy P` (or `ag home new NAME
#     --policy P`), else [policies] default -- fixed once the gatherer has been
#     read with it;
#   - its pollers: `--poller X ...`, else [pollers] default -- edit
#     gatherer.toml to change them at any time.
# Policies and pollers are chosen apart and know nothing of each other: any
# pair runs so long as every event type the pollers output is one of the
# policy's (ag refuses a run otherwise).
# `ag home list` shows the catalog as it resolves; `ag home show NAME` a gatherer.

# ================================================================ policies

[context]
policy = "proactive_context_manager"   # the policy a new gatherer gets when none is named

# The LLM the policies call. `model` is a coding agent on its own login,
# claude-code/<model> or codex/<model>, or any other "provider/model" through LiteLLM,
# e.g. "gemini/gemini-3.8-flash". `api_base` and `key_env` are for LiteLLM only; without
# `key_env`, the key is the provider's own variable, e.g. GEMINI_API_KEY.
[context.model]
model = ""                              # required: no default (LIGHTHOUSE_LLM_MODEL)
# api_base = "http://127.0.0.1:4011/v1" # a LiteLLM proxy, or any OpenAI-compatible endpoint (LIGHTHOUSE_LLM_URL)
# key_env = "LITELLM_KEY"               # the variable holding the key (LIGHTHOUSE_LLM_KEY)

# ---------------------------------------------------------------- available policies
# Every policy a gatherer may run.

# Earlier history as sections, built in the background; file-change notices; the user's
# requests to the other channels, shown during a task.

# A variant: the same class, other options. Its budgets must add up to less than its
# max_context_tokens; the rest is headroom before the next build.
# [policies.available.pcm_small]
# class = "lighthouse.agents.context.policies.proactive_context_manager:ProactiveContextManager"
# [policies.available.pcm_small.options]
# max_context_tokens = 100000
# all_task_tokens = 30000
# parallel_index_tokens = 15000
# keep_temporal_relevant_tokens = 7500
# keep_task_relevant_tokens = 7500
# keep_previous_task_tokens = 7500
# keep_so_far_tokens = 7500
# keep_pinned_tokens = 5000

# Your own: a Policy subclass (or a factory) in plugins/mine.py, built with whichever of
# format=, llm=, options= it takes.
# [policies.available.mine]
# file = "mine.py"
# class = "MyPolicy"
# options = {}

# ================================================================ pollers


[groups]
context_sources = ["file_activity"]   # the context sources a new group has on (were [pollers] default)
''',
    '[cli] alone': '''[start]
group = "work"

[groups]
context_sources = []   # a new group's context sources (there was no [pollers])
''',
    'no [cli.harnesses]': '''[start]
group = "."
[agents]
chat = "terminal"

[groups]
context_sources = []   # a new group's context sources (there was no [pollers])
''',
    'unknown keys': '''[context]
policy = "p"
who = 1
[context.policies.p]
class = "m:P"
extra = 2
[start]
group = "g"
other = true
[harnesses.claude]
command = ["claude"]
unknown = "x"
[agents]
chat = "nonsense"

[groups]
context_sources = []   # a new group's context sources (there was no [pollers])
''',
    'wrong types': '''platform = "x"
pollers = 3
[context]
policy = 5
llm = "x"
[start]
harnesses = "x"

[groups]
context_sources = []   # a new group's context sources (there was no [pollers])
''',
    'wrong types 2': '''[context]
available = 3
[harnesses]
claude = 1
[agents]
trust_folders = "no"
chat = 5

[groups]
context_sources = ["file_activity"]   # the context sources a new group has on (were [pollers] default)
''',
    'a harness named a command': '''[harnesses.stop]
command = "x"

[groups]
context_sources = []   # a new group's context sources (there was no [pollers])
''',
    'a launcher named': '''[harnesses.claude]
launcher = "ag.x:Y"

[groups]
context_sources = []   # a new group's context sources (there was no [pollers])
''',
    'a policy with pollers': '''[context.policies.p]
class = "m:P"
pollers = []

[groups]
context_sources = []   # a new group's context sources (there was no [pollers])
''',
    'a policy with no class': '''[context.policies.p]
file = "p.py"

[groups]
context_sources = []   # a new group's context sources (there was no [pollers])
''',
    'a class not module:Class': '''[context.policies.p]
class = "P"

[groups]
context_sources = []   # a new group's context sources (there was no [pollers])
''',
    'a poller not a table': '''
[groups]
context_sources = []   # the context sources a new group has on (were [pollers] default)
''',
    '[pollers] default not names': '''
[groups]
context_sources = ["file_activity"]   # the context sources a new group has on (were [pollers] default)
''',
    'an url, no key_env': '''[context.model]
model = "x/y"
url = "http://h/v1/responses/"
class = "m:L"
log_prompts = true

[groups]
context_sources = []   # a new group's context sources (there was no [pollers])
''',
}

#: Each group file case (test_settings_files' GROUPS) as the home move rewrites it.
MOVED_GROUPS: dict = {
    'as ag writes it': '''# The gatherer g: its policy (fixed once it has been read), and its
# pollers (change them any time). Made from ~/.ag/config.toml.
policy = "proactive_context_manager"
context_sources = ["file_activity"]

[options]
# this gatherer's overrides of the policy's options
min_context_tokens = 7
''',
    'empty': '',
    'not TOML': '''policy = 
[options
''',
    'not UTF-8': b'policy = "\xff"\n',
    'context sources': '''policy = "p"
context_sources = ["files_changed"]
''',
    'no sources': '''policy = "p"
context_sources = []
''',
    'no pollers': '''policy = "p"
context_sources = []
''',
    'nothing said of pollers': 'policy = "p"\n',
    'unknown keys': '''policy = "p"
who = 1
[options]
x = 1
[mystery]
y = 2
''',
    'no policy': 'context_sources = ["file_activity"]\n',
    'wrong types': '''policy = 5
context_sources = "files_changed"
options = 3
''',
    'pollers a word': '''policy = "p"
pollers = "fc"
''',
}
