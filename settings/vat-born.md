+++
title = "Vat-Born"
tagline = "Gritty frontier sci-fi aboard a failing cylinder colony ship: clone vats, a stalking predator, failing air, and wary scavengers."
default_name = "Clone 1"
default_background = "Freshly decanted deck-hand with a handful of half-remembered maintenance instincts"
starting_place = "The Vat Bay"
starting_place_description = "It smells of brine and hot dust. Rows of clone vats line the walls, most of them dark; yours stands open, still dripping. A water tap juts from the wall by the door, its handle worn bright. Somewhere behind the bulkheads, something big hums, steady as breath."
starting_connections = ["The Workshop", "The Storeroom", "The Bulkhead"]
starting_gear = ["grey shipsuit", "pocket pry-bar"]
starting_supply = 1
starting_day = 1
starting_phase = "morning"
respawn_note = "A seeded day or two after the last clone dies, a fresh vat cycles open in the Vat Bay. The new clone knows the general layout of the decks already explored, but the ship moved on while nobody was awake, and the previous clone's body and kit still lie where they fell."

[[starting_clocks]]
name = "Air Recycler Failing"
kind = "threat"
segments = 6
filled = 1
visible = true
description = "The steady hum behind the vat bay walls stutters now and then. Telegraph with stale air, a pulsing red warning light, and then total failure — suffocating the home section until repaired."

[[starting_clocks]]
name = "The Predator Stalks"
kind = "threat"
segments = 6
filled = 0
visible = false
description = "Something large hunts the darkened decks beyond the bulkhead. Telegraph through parallel claw scores, tracks in corridor dust, a fresh kill in a side room, and screams in the dark at night before it hunts the PC directly."

[[starting_gm_notes]]
key = "home_section"
text = "Home section layout: The Vat Bay (water tap, clone vats, air recycler behind the wall) connects east to The Workshop (rusted vises, cracked fabricator, salvageable tools), west to The Storeroom (empty shelves, one hidden ration bar under a fallen pallet), and north to The Bulkhead (a huge pressure door standing half-open, long parallel claw marks scored into its far side, leading out to the dark ship corridors)."

[[starting_gm_notes]]
key = "ship_and_factions"
text = "The ship is a massive, half-dead Long Sun-style cylinder colony ship drifting between stars. Beyond the bulkhead: failing strip-lit corridors, galley, hydroponics bay (pale shoots), med bay, crew quarters, machine shop (hand lamp, spare parts), chapel (recent candle stubs!), pump room, and lower decks. A wary scavenger clan (descendants of earlier wakers or survivors) lives deeper down — neutral at first, willing to trade parts and food, fiercely territorial over their salvage. Rumor holds there is a sealed Captain's Bridge far fore."
+++

# Setting: Vat-Born

Gritty "space Montana" frontier sci-fi in the register of Gene Wolfe's *Book of the Long Sun*, *RimWorld*, and *Caves of Qud*.

## Tone & World
- **Industrial, worn, and eerie.** Brine, hot dust, rust, failing strip lights, cold drafts moving through huge hollow decks. Not shiny starship chrome — a centuries-old steel world falling apart around whoever wakes inside it.
- **Diegetic permadeath.** If the PC dies, they stay dead where they fell with all their gear. A new clone decants from another vat days later — inheriting the ship's real state, the ticking clocks, and the chance to find their own earlier body.
- **Fortify and push deeper.** The home section (Vat Bay, Workshop, Storeroom, Bulkhead) can be repaired and fortified using progress clocks (e.g. `Repair Air Recycler`, `Reinforce the Bulkhead`, `Restore Workshop Fabricator`) — answering the ship's threats directly.
- **Telegraph lethality.** The predator is genuinely deadly in a straight fight without preparation, light, weapons, or traps. Always foreshadow with tracks, kills, and distant cries before it strikes.

## Running the World
- Respect the home section's concrete landmarks (Vat Bay, Workshop, Storeroom, Bulkhead) and expand outward organically into ship decks (corridors, galley, hydroponics, med bay, machine shop, chapel, crew quarters, pump room) using `upsert_place`.
- Introduce other vat-wakers (potential allies with their own needs and agendas — never yes-men) and the wary scavenger clan once the PC pushes deeper into the decks.
- Keep narration close, sensory, and terse — 1 to 3 short paragraphs per turn.
