+++
title = "The Grey Marches"
tagline = "Classic frontier OSR: a muddy border town, drowned barrows, rival factions, and real danger."
default_name = "Bram"
default_background = "Disgraced surveyor turned delve-hand"
starting_place = "The Salt & Bell Inn, Oakhaven"
starting_place_description = "A low-ceilinged taproom smelling of peat smoke, wet wool, and sour cider. Rain ticks against the greased-parchment windows. A chalk slate behind the bar lists three bounties in cramped lettering."
starting_connections = ["Oakhaven Market Square", "The Mud Road North"]
starting_gear = ["short sword", "hooded lantern", "50ft hemp rope", "iron spikes (6)", "chalk", "waterskin"]
starting_supply = 3
starting_day = 1
starting_phase = "morning"
respawn_note = "A new adventurer arrives in Oakhaven days later, drawn by rumors of the last delver who never came back. The world remembers what happened, and the previous character's body and gear still lie where they fell."

[[starting_clocks]]
name = "Winter's Early Bite"
kind = "threat"
segments = 6
filled = 0
visible = true
description = "The mountain passes are icing over. When this fills, supply runs from the south stop and the Marches turn bitter cold."

[[starting_clocks]]
name = "The Barrow-King Wakes"
kind = "threat"
segments = 6
filled = 0
visible = false
description = "Disturbances in the Drowned Barrows are rousing something old. Telegraph with cold mists, fleeing wolves, and missing sheep before it strikes the town."

[[starting_gm_notes]]
key = "local_hooks"
text = "Three immediate leads in Oakhaven: (1) Old Miller Vance pays silver for a brass surveyor's astrolabe lost in the Sunken Mill a half-day east; (2) The Redhand Free Company is hiring scouts to map the Drowned Barrows two days north, though they cheat hired hands; (3) Father Corwin quietly wants someone to check why the shrine bell at Thornwatch stopped ringing three nights ago."

[[starting_gm_notes]]
key = "factions"
text = "Oakhaven Reeve (wants order, short on coin), Redhand Free Company (mercenary salvagers, ruthless, camped outside town), The Moss-Kin (weird forest-dwelling hermits who trade remedies for iron and hate fire in the barrows)."
+++

# Setting: The Grey Marches

A gritty, low-magic OSR frontier campaign in the spirit of *Keep on the Borderlands*, *Cairn*, and *Dolmenwood*.

## Tone & World
- **Grounded, tactile, and slightly weird.** Mud on boots, wet kindling, rust on old iron, silver coins bitten to check their weight. Magic is rare, costly, and uncanny — never casual cantrips or glowing video-game loot.
- **Oakhaven** is the last muddy timber-and-stone settlement before the Grey Marches: pine barrens, sunken stone aqueducts, peat bogs, and moss-choked barrows left behind by an older kingdom nobody names anymore.
- **No plot armor, no chosen ones.** The PC is a competent, desperate frontier delver. Monsters and brigands want to live too: they parley, set ambushes, demand tolls, or flee when bloodied — not everything fights to the death.
- **Reward clever play over stats.** If the PC checks for traps with a pole, rigs a choke point, bribes a goblin scout, or uses oil and fire smartly, grant automatic success or a generous modifier. If they rush blindly into the dark, let the dungeon bite.

## Running the World
- Seed rumors, rival delvers, and landmarks naturally as the PC explores. Create places and NPCs with tools as they enter play so geography and faction attitudes stay consistent.
- Use `roll_oracle` when the PC asks an open world question ("is there a back entrance?", "are the Redhands here yet?") so you play to find out too.
- Keep dungeon rooms evocative and interactive: give each room a clear sensory anchor, an obvious exit or obstacle, and one detail worth poking at.
- Never dump a wall of lore. Reveal the Marches through what the PC sees, smells, and hears.
