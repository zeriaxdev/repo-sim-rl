// Plain names shared by both pages and the map.
export const TYPE_LABELS = {
  trudge: "Trudge", gnome: "Gnome", robe: "Robe", headman: "Headman",
  huntsman: "Huntsman", snatcher: "Snatcher", cleanup: "Cleanup Crew", bella: "Bella", clown: "Clown",
  animal: "Animal", reaper: "Reaper", rugrat: "Rugrat", spewer: "Spewer", duck: "Apex Predator", tick: "Tick",
  shadow: "Shadow Child", peeper: "Peeper", elsa: "Elsa", oogly: "Oogly", gambit: "Gambit", heart: "Heart Hugger",
  mentalist: "Mentalist", banger: "Banger", birthday: "Birthday Boy", bowtie: "Bowtie", hidden: "Hidden",
  upscream: "Upscream", virus: "Virus", tumbler: "Chef", headgrab: "Headgrab", loom: "Loom",
};
const SCENARIO_LABELS = {
  gnomes: "Gnomes", bangers: "Bangers", apex: "Apex Predator", shadow_child: "Shadow Child", chef: "Chef",
  mixed: "Mixed", hard_mix: "Hard mix", hard_mix_v10: "Hard mix 2", hard_mix_v15: "Hard mix 3",
  actual_map_roster: "Enemies from the real map",
};
export const labelType = (t) => TYPE_LABELS[t] || t || "Unknown";
export const labelScenario = (k) => SCENARIO_LABELS[k] || TYPE_LABELS[k] || k || "—";

/** What the robot is doing, in words. */
export function describeAction(sim) {
  const p = sim.player, loot = sim.loot || {};
  switch (p.option) {
    case "CONTINUE":
      return p.carrying ? "Carrying loot to extraction" : loot.dropped ? "Going back for the loot" : "Heading to extraction";
    case "CROUCH_FREEZE": return "Crouching still";
    case "MOVE_TO_COVER": return "Moving behind cover";
    case "FLEE": return "Running away";
    case "GRAB_THROW": return "Grabbing and throwing";
    case "SNEAK": return "Sneaking";
    case "SPRINT": return "Sprinting";
    case "SLIDE": return "Sliding";
    case "JUMP": return "Jumping over an obstacle";
    case "TUMBLE": return "Diving at an enemy";
    case "HIDE": return "Hiding under furniture";
    case "THROW_LOOT": return "Throwing the loot at an enemy";
    case "SLAM": return "Slamming a stunned enemy";
    case "WEAPON": return `Using the ${sim.weapon ? sim.weapon.name.toLowerCase() : "weapon"}`;
    case "KNOCKED": return "Knocked over";
    default: return p.option || "—";
  }
}

/** One line for the event feed, or null for events only the map shows. */
export function describeEvent(e) {
  const who = labelType(e.who);
  const stun = e.stun > 0 ? ", stunned" : "";
  switch (e.kind) {
    case "hurt": return { tone: "bad", text: `Lost ${e.v} health${e.by ? ` to ${labelType(e.by)}` : ""}` };
    case "heal": return { tone: "good", text: `Healed ${e.v}` };
    case "knocked": return { tone: "bad", text: `Knocked over for ${e.v} s` };
    case "kill": return { tone: "good", text: `${who} is dead` };
    case "hit": {
      const how = { slam: "Slammed", tumble: "Dived into" }[e.how];
      if (how) return { tone: "hit", text: `${how} ${who} for ${e.v}${stun}` };
      return { tone: "hit", text: `${e.how === "loot" ? "Thrown loot" : e.how} hit ${who} for ${e.v}${stun}` };
    }
    case "throw": return e.hit ? null : { tone: "muted", text: "Threw the loot and missed" };
    case "shot": case "swing": return e.hit ? null : { tone: "muted", text: `${e.how} missed` };
    default: return null;
  }
}
