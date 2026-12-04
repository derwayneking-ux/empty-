# Bundled skills

Skills are instructions Atlas loads when a task matches them, in the [Agent Skills](https://agentskills.io)
`SKILL.md` format. Atlas lists them in the Skills page and offers them to the model through `skill_list` and
`use_skill`.

| Pack | From | Licence | Changes |
| --- | --- | --- | --- |
| `superpowers/` | [obra/superpowers](https://github.com/obra/superpowers) | MIT (`superpowers/LICENSE`) | Copied unchanged. Skills that need Claude Code scripts or a browser companion server were left out. |
| `caveman/` | [JuliusBrussee/caveman](https://github.com/JuliusBrussee/caveman) | Apache-2.0 (`caveman/LICENSE`, `caveman/NOTICE`) | Copied unchanged. "Caveman" is a trademark of Julius Brussee; Atlas refers to it by name only. |
| `atlas/` | Written for Atlas | Part of Atlas | Game-dev skills for the GameDev and Unreal tools. |

These skills were written for coding agents. When Atlas serves one, it adds a short note mapping their terms to
Atlas: a "subagent" is Atlas's `delegate` tool, terminal commands go through `shell_run` (with approval), and a
step that needs a tool Atlas does not have is skipped and said so.

Your own skills go in the `skills` folder inside Atlas's data folder (one folder per skill with a `SKILL.md`).
Atlas checks them for hidden characters and instruction-like text and shows anything it finds before use.
