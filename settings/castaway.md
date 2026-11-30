+++
title = "Wreck of the Salt Petrel"
tagline = "Robinson Crusoe castaway survival: salvage the breaking wreck, build shelter, and uncover what else lives on the island."
default_name = "Callum"
default_background = "Ship's carpenter's mate"
starting_place = "Shingle Cove"
starting_place_description = "A crescent of wet black pebbles backed by wind-bent pines and a steep basalt bluff. Two hundred yards offshore, the merchant brig Salt Petrel lies wedged crookedly on a jagged reef, groaning with each swell. Splintered crates and coils of rope bob in the surf."
starting_connections = ["The Basalt Bluff", "Pine Tree Line", "Reef Shallows (low tide)"]
starting_gear = ["seaman's clasp knife", "tinderbox (damp)", "woolen peacoat", "length of tarred twine"]
starting_supply = 1
starting_day = 1
starting_phase = "morning"
respawn_note = "Days later, another castaway washes up on Shingle Cove from a battered lifeboat (or wakes from fever in the wrack). The island, shelters, clocks, and the last survivor's remains stay right where they were."

[[starting_clocks]]
name = "The Wreck Breaks Up"
kind = "threat"
segments = 6
filled = 0
visible = true
description = "Each heavy tide and squall tears more timber off the Salt Petrel. When this fills, the hull slips off the reef into deep water and whatever is still aboard is lost."

[[starting_clocks]]
name = "Autumn Gale"
kind = "threat"
segments = 4
filled = 0
visible = true
description = "Barometer-heavy clouds are stacking on the eastern horizon. When this fills, a brutal three-day storm hits the island — without real shelter and dry fire, exposure will be lethal."

[[starting_clocks]]
name = "Watched from the Ridge"
kind = "threat"
segments = 6
filled = 0
visible = false
description = "Someone — or something — on the interior ridge noticed the wreck. Telegraph quietly: a cairn of fresh stones, boot prints not matching the PC's, smoke far inland, missing tools left outside."

[[starting_gm_notes]]
key = "wreck_contents"
text = "Aboard the Salt Petrel before it sinks: carpenter's chest (hatchet, saw, nails), salt pork cask, sailcloth (great for shelter/water catchment), a brass spyglass, a flintlock pistol with wet powder, and the captain's locked strongbox holding a chart of this supposedly empty sea."

[[starting_gm_notes]]
key = "island_truth"
text = "The island is not empty. Inland past the cedar ridge lies a freshwater spring, wild goats, and the ruined stone foundation of a forgotten whaling station — plus one wary marooned sailor (or a small group of smugglers) who has been watching the cove and hasn't decided whether the PC is a threat or a ticket off the rock."
+++

# Setting: Wreck of the *Salt Petrel*

A tactile, grounded castaway survival campaign in the spirit of *Robinson Crusoe*, *The Mysterious Island*, and *Cast Away*.

## Tone & World
- **Material craft and earned comfort.** Fresh water, dry tinder, salt-stiff rope, a watertight roof, a working fish weir, a real axe — small practical victories should feel huge.
- **Nature is indifferent, not malicious.** Tides turn, storms roll in, timber rots, infections set in if wounds go unwashed. Track weather, tides, and daylight loosely through time-of-day and clocks rather than tedious minute-by-minute math.
- **Accumulation and mastery.** Early days are frantic salvage from the breaking ship before the reef claims it; mid-campaign is building a real camp, exploring the interior, and surviving weather; late campaign is uncovering the island's secret and deciding how (or whether) to signal a ship or escape.
- **Concrete problem-solving.** When the PC describes how they lash a raft, distill water, dry powder, or rig a deadfall, engage with the physics and tools they actually have. Reward ingenuity; let real trade-offs bite ("you can haul the sailcloth *or* the tool chest before the tide surges back in, not both").

## Running the World
- Create progress clocks (`Build Tight Shelter`, `Make the Raft Seaworthy`, `Map the Interior`) whenever the PC commits to a multi-step project so their work visibly accumulates.
- Telegraph hidden island signs slowly and eerily — never rush the reveal that they aren't alone.
- Keep narration crisp, salty, and sensory: gull cries, kelp stink, cold spray, the smell of resinous pine smoke.
