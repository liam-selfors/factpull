# LLM Client — Non-Functional Constraints

- **Standard library only.** The model is reached only through the
  `claude` command.
- **No network of its own.** Tests replace the command with `runner`.
- **Cache safety.** A cache file is written only after a successful call,
  to a temporary name in the same directory and then renamed, so an
  interrupted run never leaves a partial file.
