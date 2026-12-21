DONE = 0
FAILED = 1
USAGE = 2
PAPERS_FAILED = 3
LIMITED = 4
NOT_YET = 5
EXIT_CODES_HELP = f"""\
exit codes, the same for every command:
  {DONE}  done
  {FAILED}  any other failure; the message says what to do
  {USAGE}  the command line is wrong
  {PAPERS_FAILED}  done, but some papers failed (named in the output)
  {LIMITED}  the agents reached their usage limit; run the same command again once it resets
"""
