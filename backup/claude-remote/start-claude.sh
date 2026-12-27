#!/usr/bin/env bash
cd ~/kitchen-dashboard
while true; do
  $HOME/.local/bin/claude remote-control --name "Kitchen Pi" --continue || $HOME/.local/bin/claude remote-control --name "Kitchen Pi"
  sleep 15
done
