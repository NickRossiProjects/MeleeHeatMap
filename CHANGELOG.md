# Changelog

Versions are v33 (the heatmap this is based on, from the `v33` branch) followed by the revision number.

- **v33.80** The SLP Analyzer is part of Bubble Theory now: press Analyze Replays under Player Bubble, or while it waits for
  Dolphin. Results are used at once, without a restart. It works in the background and pauses while a game is playing.
  Earlier results and replays already read are kept.
- **v33.79** Where Attacks Pay Off: a new Player Bubble that shows how your attacks from each distance have gone, for each
  matchup too. Run SLP Analyzer 1.17 once for it.
- **v33.67** Keep the Full DI Range Too leaves everywhere DI could have taken them on screen with a true combo, for each
  move. Choosing a preset no longer changes the size of the settings window, or where you had scrolled to.
- **v33.66** Follow-ups and the heatmap count all the lag of the move you are in. Hitlag comes before the endlag, not
  during it. An aerial that has not landed yet brings its own landing lag, or none if it auto-cancels. Landing lag is
  counted in real frames, and is the lag you really got, L-cancelled or not. Throws have endlag. The stun count is no
  longer a frame high during hitlag, and a follow-up is only true if it lands before they can shield.
- **v33.65** Show Full DI Range covers throws, from the moment they let go, and hits that leave someone standing, such
  as shine at low knockback: there it shows how far they slide and the little that holding the stick can shift it.
  Softer by default: the heatmap and player bubble at 70% opacity, the DI lines and full DI range at 90%. The curves
  that mark every few frames stand out more. See-through DI lines are sharper, and quicker to draw.
- **v33.64** Overlay Opacities is at the top of Picture and starts open.
- **v33.63** The "Attacks" dropdown is gone: tick or untick Grabs in Moves Counted instead.
- **v33.62** Presets: save the settings under a name at the top of the settings window, and switch between them. The one chosen
  last is used again next time.
- **v33.61** Separate opacities for the heatmap, DI lines, full DI range and player bubble, under Picture > Overlay Opacities. 100% is
  the usual look. They replace "Opacity".
- **v33.60** "Show Trajectory for No DI" is next to "Show Full DI Range", and also works for the DI lines: in hitlag and until the
  stun is over. Without it, only the DI they are holding is shown. Clearer READMEs.
- **v33.59** One section, "DI, Stun and Combos", instead of two. "Show Successful Hitboxes" is gone.
- **v33.58** "Leave True Combos on Screen" and its settings are under DI Lines. "Show Full DI Range" starts switched off.
  The heatmap's "Show" is now called "Outline/Fill".
- **v33.57** The DI area is gray instead of blue, so that it is not taken for port 2 and only the red of a KO stands out.
- **v33.56** DI lines, the DI area and combo paths run through the middle of the body instead of the feet. What KOs is still
  worked out from the point the game itself uses.
- **v33.55** The DI area stays, fainter, until the stun is over, with the path they took on top.
- **v33.54** The DI still possible during hitlag is shown as an area, red where it would KO, instead of two blue lines. "Show Full DI
  Range" turns it off.
- **v33.53** The settings window stays open where you put it when a replay or game ends and the next one starts. Nothing pops
  up in between. Each ring of the player bubble has its radius written on it; "Show Radius" turns that off.
- **v33.52** Spacing Habits: separate rings for each matchup with 10 or more games. Run the SLP Analyzer (1.16 or later) once
  more to get them. "Separate Rings for Each Matchup" turns it off.
- **v33.51** Outlines are smooth at 11 and 12 frames ahead too, without making it slower.
- **v33.50** Less jitter: what is drawn follows the game's own frame count instead of the clock, and each heatmap is worked
  out ahead and shown together with the frame it belongs to. The delay itself is the same as before.
- **v33.49** Circles have the shape they had before v33.48 again, without the flat sides, at the same speed.
- **v33.48** Much quicker with several characters or many frames ahead: about three times as many heatmap updates a second at
  11 frames. A new Contrast, Border-High, has a bright and black edge that stands out on any stage.
  The Hitbox Data section is gone, as nothing is left to check; anything still missing is learned without it.
- **v33.47** Kirby's Hammer on the ground. Fire Fox and Fire Bird are drawn in the direction they are really flying, also along
  the ground, instead of always straight up.
- **v33.46** The dash attacks of Bowser, Donkey Kong, Luigi and Roy, measured in the real game, are built in. No normal attack
  is missing or estimated any more. A reading that straddles two frames is no longer learned from.
- **v33.45** Learning hitboxes from the game now works when frames are missed, by joining several uses of a move, and shows
  how many frames are to go. Measured in the real game and built in: Jigglypuff's dash attack and Roy's down air. Checking
  moves also saves what it measured, stages of longer moves included.
- **v33.44** Outline and Pixel Size moved to Picture, and Hitbox Data is folded away at the end. "Frames of Stun Left" is now
  "Frames of Stun Remaining".
- **v33.43** "Reaction or Read?" is gone. Reaction Time uses the same times for everyone, 15 frames quick and 20 typical,
  instead of each player's own. Every setting is capitalized like a headline.
- **v33.42** A paler pink icon.
- **v33.41** The heatmap has a Reach menu: Show All, Show Overlap Only, or Show Exclusion Only (where one can hit and the
  other cannot).
- **v33.40** Reach Overlap is now a tick box under Heatmap, so it can be used together with the bubble.
- **v33.39** A new display, "Reach Overlap": only the area that both characters could hit within the frames ahead.
- **v33.38** "Reaction or Read?" labels only attacks that threatened you, from their real hitboxes, facing and movement, and
  says whether each would have hit. Needs SLP Analyzer 1.14 for the usual share.
- **v33.37** "Play Style": labels each attack as walling, running in, up close, bait and punish or whiff punish, and shows
  the mix this game next to the usual one, for one or both players. Needs SLP Analyzer 1.13 for the usual mix.
- **v33.36** "Reaction or Read?" appears far more often: it counts attacks, grabs, shields, jumps and dodges, on the ground
  and in the air. "Where Attacks Work" is gone, so Spacing Habits is the default again.
  The icon is the pink bubble at every size.
- **v33.35** The Player Bubble now shows where your attacks work: green where they pay off, amber where they are about even,
  with your best moves from that distance. "Reaction or Read?" replaces "When I Decide". Reaction Time says where its
  numbers come from and leaves out Fox's laser. Needs SLP Analyzer 1.11.
- **v33.34** The stun number takes the colour of the follow-up verdict.
- **v33.33** Widescreen is read from the game instead of guessed from the window's shape, and neither Slippi's replay controls nor a window on top of Dolphin change the picture shape any more.
- **v33.32** Finished combos stay for 1 second by default, and the time can be set in half seconds.
- **v33.31** The overlay finds the game picture inside Dolphin's window by itself, leaving out the toolbar and the replay
  seek bar, so it needs no manual size. Stretched and 16:10 pictures are recognised.
- **v33.30** When the game or Dolphin closes, the overlay stays open and waits for the next one, keeping your settings.
  Grab range is a softer, more see-through purple.
- **v33.29** Character data. Dash attacks added for Jigglypuff, Luigi, Mario, Yoshi and Roy, and Roy's down air. Projectiles
  are predicted before they are fired for Mario, Dr. Mario, Luigi, Pikachu, Pichu, Ness and Sheik. Fox's and Falco's laser
  height corrected. Specials that were shown too early now start on the right frame (Ness, Mewtwo, Kirby, Luigi, Pikachu,
  Pichu, Roy, Mario, Dr. Mario, Ice Climbers). Missing or estimated hitboxes are learned from the game, and the rest can be checked against it.
- **v33.28** The waiting window is tidied away safely.
- **v33.27** Bubblegum icon for the standalone program.
- **v33.26** Standalone Windows program. The overlay waits for Dolphin and a game instead of closing.
- **v33.25** Menu choices in the settings are capitalized.
- **v33.24** The Moves list starts open.
- **v33.23** Section titles in the settings are capitalized.
- **v33.22** Heatmap edges stay smooth up to 10 frames ahead (was 8). Combo hitboxes are off by default, and clearer names
  for two of the combo settings.
- **v33.21** True combos: the hitboxes can be hidden.
- **v33.20** True combos: the path without DI is hidden unless asked for, and the heatmap can be hidden while one is shown.
- **v33.19** The hitstun line is coloured by the stun left: yellow, pink, then violet as it runs out. Each hit shows
  the victim's stick and how much of the largest possible turn it gave.
- **v33.18** "Leave true combos on screen": the hitboxes that landed and the path really taken, fixed to the stage.
- **v33.17** Dark background behind the stun number and follow-up text.
- **v33.16** DI lines have their own port ticks. Unticked moves no longer count while already
  under way (get-up attacks, landing hitboxes, later parts of specials). Unticking Neutral special in "Moves counted" also leaves lasers
  already in flight out of the follow-up check.
- **v33.15** The follow-up check runs on its own and is faster, so it no longer slows the heatmap down.
- **v33.14** The follow-up check no longer counts a hit that already landed, and ignores anything more than 10 frames
  after the stun. Stun number labelled. Windowed sizes are the default, with a "Fullscreen Windowed" button.
- **v33.13** Stun counter, and a check of whether a follow-up can hit before the stun ends.
- **v33.12** Settings and profiles now live in `.bubble-theory`. Profiles saved under the old name are still found.
- **v33.11** Renamed to Bubble Theory (was melee-reach). Saved data stays where it was.
- **v33.10** Version numbers: `--version`, the settings window title and the start-up line.
- **v33.9** "When I decide" bubble. Box shape removed. Needs SLP Analyzer 1.5 or later.
- **v33.8** Settings grouped, and hidden when they do nothing. "Outside commit range" shown when the mixed range is unknown.
- **v33.7** Another player profile included in the download.
- **v33.6** A second bubble, for both players at once.
- **v33.5** Port ticks only affect the heatmap. Habit rings stay without an opponent.
- **v33.4** Profiles for other players, by connect code.
- **v33.3** Characters without saved habits borrow the most-played character's.
- **v33.2** Spacing habits and reaction time bubbles around the player, replacing the reach bubbles.
- **v33.1** First bubble mode: reach bubbles and hit zone.

## The separate SLP Analyzer, until v33.79

- **1.18** No more report: it only reads your replays and saves what the overlay shows. The Character and Against choices,
  which only changed the report, are gone with it.
- **1.17** Saves how your attacks go from each distance for the overlay (v33.79 or later), for each matchup with 10 or
  more games too.
- **1.16** Spacing by matchup: with 10 or more games against a character, your commit line against them is worked out on its
  own. Shown in the report, and used by the overlay (v33.52 or later).
- **1.15** "Reaction or read?" is gone, and reaction times are no longer saved for the overlay.
- **1.14** "Reaction or read?" counts only attacks that threatened you: their hitbox came within 10 units of where you were
  when it began.
- **1.13** Play style: how often you wall, run in, stay close, bait or punish a miss, and how each goes. Feeds the overlay
  (v33.37 or later).
- **1.12** "Reaction or read?" counts shields, jumps, grabs and dodges as well as attacks, on the ground and in the air.
  Icon: the pink bubble at every size.
- **1.11** Where your attacks work, by distance and move, and how many of your answers to an attack were too soon to be a
  reaction. Both feed the overlay (v33.35 or later).
- **1.10** Bubblegum icon for the standalone program.
- **1.9** A window for choosing replays and the player, and a standalone Windows program. A handful of games no longer
  stops the report.
- **1.8** Everything is saved in `.bubble-theory`. Profiles and read replays from the old folder are carried over.
- **1.7** Renamed to Bubble Theory SLP Analyzer (was Melee Lab). Saved data stays where it was.
- **1.6** Version numbers: `--version`, the start-up line, the report and saved profiles.
- **1.5** "When you decide" section, and decision timing for the overlay (v33.9 or later).
- **1.4** `--look` picks a player by character and colour, for recordings without connect codes.
- **1.3** Separate reports and profiles for other players with `--code`.
- **1.2** Decisions by spacing and responses to options.
- **1.1** Saves reaction times for the overlay.
- **1.0** First version: spacing, execution, reaction window and decision points.
