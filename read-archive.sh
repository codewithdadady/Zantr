#!/bin/bash
# Lets Claude read every letter that is still waiting, through your Claude login. Stop it whenever you like (Ctrl+C): every letter
# that has been read is saved, and the next start goes on from there. At a usage limit it sleeps and goes on by itself.
#
#   1. Haiku reads everything once, so that the whole site is filled soon
#   2. Sonnet reads the letters again, those with trades, cash levels and lessons first; its answers take the place of the first ones.
#      On letters all three read, it found the same purchases and sales as Opus for less than half the price
#   3. all entries are made again from the saved answers with the newest rules (nothing is sent)
#   4. Opus writes the summaries of the topics, or brings them up to date
#
#   PAUSE=60 ./read-archive.sh   rests 60 minutes between the portions of step 2 and leaves room in your Claude plan for other work
cd "$(dirname "$0")" || exit 1
read_with() { ZANTR_AI_MODEL="$1" ZANTR_AI_WORKERS="$2" uv run zantr process --patient "${@:3}"; }
read_with claude-haiku-5-5 14 --quick --portion 700 || exit 1
read_with claude-sonnet-5-5 8 --improve --quick --portion 500 --pause "${PAUSE:-0}" || exit 1
uv run zantr rebuild --answers || exit 1
read_with claude-opus-5-5 4 --improve --portion 0
echo "All letters are read and the summaries are written."
