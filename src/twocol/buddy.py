"""Tamagotchi buddy system for twocol-cc.

Deterministic companion generation from user ID, ASCII sprite rendering,
stat cards, and command handling.
"""

from __future__ import annotations

import getpass
import time
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# PRNG System (deterministic from user ID)
# ---------------------------------------------------------------------------

def _fnv1a(s: str) -> int:
    h = 2166136261
    for ch in s:
        h ^= ord(ch)
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def _mulberry32(seed: int):
    a = seed & 0xFFFFFFFF

    def rng():
        nonlocal a
        a = (a + 0x6D2B79F5) & 0xFFFFFFFF
        t = ((a ^ (a >> 15)) * (1 | a)) & 0xFFFFFFFF
        t = (t + (((t ^ (t >> 7)) * (61 | t)) & 0xFFFFFFFF)) & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296
    return rng


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SALT = 'twocol-buddy-2026'

SPECIES = [
    'bloop', 'spark', 'nibble', 'glitch', 'kernel', 'pixel',
    'sprout', 'ember', 'frost', 'gust', 'pebble', 'moss',
    'dusk', 'prism', 'fizz', 'rumble', 'flicker', 'tangle',
]

EYES = ['·', '✦', '×', '◉', '@', '°']

HATS = ['none', 'crown', 'tophat', 'propeller', 'halo', 'wizard', 'beanie', 'tinyduck']
HAT_ART = {
    'none': '',
    'crown': '   \\^^^/    ',
    'tophat': '   [___]    ',
    'propeller': '    -+-     ',
    'halo': '   (   )    ',
    'wizard': '    /^\\     ',
    'beanie': '   (___)    ',
    'tinyduck': '    ,>      ',
}

STAT_NAMES = ['DEBUGGING', 'PATIENCE', 'CHAOS', 'WISDOM', 'SNARK']

RARITY_WEIGHTS = {'common': 60, 'uncommon': 25, 'rare': 10, 'epic': 4, 'legendary': 1}
RARITY_FLOOR = {'common': 5, 'uncommon': 15, 'rare': 25, 'epic': 35, 'legendary': 50}
RARITY_STARS = {
    'common': '★',
    'uncommon': '★★',
    'rare': '★★★',
    'epic': '★★★★',
    'legendary': '★★★★★',
}
RARITY_COLORS = {
    'common': 'dim',
    'uncommon': 'green',
    'rare': 'blue',
    'epic': 'magenta',
    'legendary': 'yellow',
}

IDLE_SEQUENCE = [0, 0, 0, 0, 1, 0, 0, 0, -1, 0, 0, 2, 0, 0, 0]

# ---------------------------------------------------------------------------
# Sprite Data — all 18 species, frame 0 ({E} = eye placeholder)
# ---------------------------------------------------------------------------

SPRITES = {
    'bloop': [
        '            ',
        '   .~~~~.   ',
        '  ( {E}  {E} )  ',
        '  (  oo  )  ',
        '   `~~~~\'   ',
    ],
    'spark': [
        '            ',
        '    \\|/     ',
        '   -{E}  {E}-   ',
        '    /|\\     ',
        '    ~~~     ',
    ],
    'nibble': [
        '            ',
        '   _/\\_/\\_  ',
        '  | {E}  {E} | ',
        '  |  nm  |  ',
        '   \\_[]_/   ',
    ],
    'glitch': [
        '            ',
        '  #=-----=# ',
        '  | {E} :: {E}| ',
        '  |  ~~  |  ',
        '  #======#  ',
    ],
    'kernel': [
        '            ',
        '  .=[  ]=.  ',
        '  | {E}  {E} |  ',
        '  |_/--\\_|  ',
        '   [____]   ',
    ],
    'pixel': [
        '            ',
        '  +-[  ]-+  ',
        '  | {E}  {E} |  ',
        '  |  <>  |  ',
        '  +------+  ',
    ],
    'sprout': [
        '            ',
        '    \\|/     ',
        '   ({E}  {E})   ',
        '   (    )   ',
        '   ~\\/\\/~   ',
    ],
    'ember': [
        '            ',
        '   ,/^^\\,   ',
        '  ( {E}  {E} )  ',
        '  ( `~~\' )  ',
        '   \'~--~\'   ',
    ],
    'frost': [
        '            ',
        '   *----*   ',
        '  / {E}  {E} \\  ',
        '  \\ ~--~ /  ',
        '   *----*   ',
    ],
    'gust': [
        '            ',
        '  ~~~  ~~~  ',
        '  ( {E}  {E} )  ',
        '   (    )   ',
        '  ~~~~~~~~  ',
    ],
    'pebble': [
        '            ',
        '  .______,  ',
        ' ( {E}    {E} ) ',
        ' (   ..   ) ',
        '  `------\'  ',
    ],
    'moss': [
        '            ',
        ' %%  %%  %% ',
        '  ({E}    {E})  ',
        '  (  --  )  ',
        ' %%%%%%%%%%% ',
    ],
    'dusk': [
        '            ',
        '   /~--~\\   ',
        '  | {E}  {E} |  ',
        '  |  ..  |  ',
        '   \\____/   ',
    ],
    'prism': [
        '            ',
        '    /\\      ',
        '   / {E}\\     ',
        '  / {E}  \\    ',
        ' /______\\   ',
    ],
    'fizz': [
        '            ',
        '  o  o  o   ',
        '  ({E}    {E})  ',
        '  ( >--< )  ',
        '   `----\'   ',
    ],
    'rumble': [
        '            ',
        '  /\\/\\/\\/\\  ',
        ' ( {E}    {E} ) ',
        ' (  GRRR  ) ',
        '  \\/\\/\\/\\/  ',
    ],
    'flicker': [
        '            ',
        '    .--.    ',
        '   ({E}  {E})   ',
        '    |--|    ',
        '    `--\'    ',
    ],
    'tangle': [
        '            ',
        ' ~\\/~\\/~\\/~ ',
        '  ({E}    {E})  ',
        '  ( \\--/ )  ',
        ' ~/~~/~~/~  ',
    ],
}

COMPACT_FACES = {
    'bloop': '({E}oo{E})',
    'spark': '-{E}{E}-',
    'nibble': '|{E}nm{E}|',
    'glitch': '#{E}::{E}#',
    'kernel': '={E}--{E}=',
    'pixel': '[{E}<>{E}]',
    'sprout': '({E}  {E})',
    'ember': '({E}~~{E})',
    'frost': '*{E}--{E}*',
    'gust': '~{E}  {E}~',
    'pebble': '({E}..{E})',
    'moss': '%{E}--{E}%',
    'dusk': '|{E}..{E}|',
    'prism': '/{E}  {E}\\',
    'fizz': '({E}><{E})',
    'rumble': '({E}GR{E})',
    'flicker': '({E}--{E})',
    'tangle': '~{E}\\//{E}~',
}

# ---------------------------------------------------------------------------
# Name & personality generation
# ---------------------------------------------------------------------------

CUTE_NAMES: dict[str, list[str]] = {
    'bloop': ['Bubbles', 'Droppy', 'Splash', 'Ripple', 'Puddle'],
    'spark': ['Zappy', 'Volt', 'Flash', 'Arc', 'Buzz'],
    'nibble': ['Chomp', 'Bitsy', 'Crunch', 'Morsel', 'Snack'],
    'glitch': ['Zippy', 'Gremlin', 'Hiccup', 'Skippy', 'Jitter'],
    'kernel': ['Colonel', 'Corny', 'Seedy', 'Poppy', 'Husk'],
    'pixel': ['Dotty', 'Raster', 'Blocky', 'Retro', 'Voxel'],
    'sprout': ['Leafy', 'Bud', 'Twig', 'Fern', 'Seedling'],
    'ember': ['Charcoal', 'Sparky', 'Cindy', 'Blaze', 'Flare'],
    'frost': ['Icicle', 'Sleet', 'Snowcap', 'Chilly', 'Brisk'],
    'gust': ['Breezy', 'Drafty', 'Wispy', 'Zephyr', 'Puff'],
    'pebble': ['Rocky', 'Boulder', 'Chip', 'Gravel', 'Cobble'],
    'moss': ['Lichen', 'Ferny', 'Clover', 'Turf', 'Mulch'],
    'dusk': ['Shade', 'Dimly', 'Twilit', 'Dusky', 'Moony'],
    'prism': ['Shimmer', 'Glint', 'Facet', 'Gleam', 'Lumen'],
    'fizz': ['Soda', 'Bubbly', 'Tonic', 'Popfiz', 'Spritz'],
    'rumble': ['Quake', 'Thud', 'Tremor', 'Basalt', 'Bouldy'],
    'flicker': ['Wicky', 'Candle', 'Glow', 'Dimmie', 'Lucent'],
    'tangle': ['Knotty', 'Snarl', 'Twisty', 'Braid', 'Weaver'],
}

PERSONALITIES = [
    'obsessed with clean diffs',
    'mass-deletes TODO comments for fun',
    'types at 200 WPM but only typos',
    'thinks every bug is a feature',
    'refactors in dreams',
    'speaks exclusively in stack traces',
    'naps during long builds',
    'collects rare exit codes',
    'whispers commit messages to the void',
    'believes tabs are a personality trait',
]

# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------


@dataclass
class CompanionBones:
    species: str
    rarity: str
    eye: str
    hat: str
    shiny: bool
    stats: dict[str, int]
    # Soul fields (set after hatch, not deterministic)
    name: str = ""
    personality: str = ""
    hatched_at: float = 0.0


@dataclass
class Companion:
    # Bones (deterministic)
    species: str
    rarity: str
    eye: str
    hat: str
    shiny: bool
    stats: dict[str, int]
    # Soul (persisted)
    name: str
    personality: str
    hatched_at: float  # timestamp


# ---------------------------------------------------------------------------
# Roll functions
# ---------------------------------------------------------------------------


def roll_companion(user_id: str) -> CompanionBones:
    """Generate companion deterministically from user ID."""
    seed = _fnv1a(user_id + SALT)
    rng = _mulberry32(seed)

    # Roll rarity
    roll = rng() * 100
    rarity = 'common'
    for r, w in RARITY_WEIGHTS.items():
        roll -= w
        if roll < 0:
            rarity = r
            break

    # Roll species
    species = SPECIES[int(rng() * len(SPECIES))]

    # Roll eye
    eye = EYES[int(rng() * len(EYES))]

    # Roll hat (common always gets none)
    if rarity == 'common':
        hat = 'none'
        rng()  # consume the roll to keep sequence aligned
    else:
        hat = HATS[int(rng() * len(HATS))]

    # Roll shiny
    shiny = rng() < 0.01

    # Roll stats
    floor = RARITY_FLOOR[rarity]
    peak = int(rng() * 5)
    dump = int(rng() * 5)
    while dump == peak:
        dump = int(rng() * 5)

    stats: dict[str, int] = {}
    for i, name in enumerate(STAT_NAMES):
        if i == peak:
            stats[name] = min(100, floor + 50 + int(rng() * 30))
        elif i == dump:
            stats[name] = max(1, floor - 10 + int(rng() * 15))
        else:
            stats[name] = floor + int(rng() * 40)

    return CompanionBones(
        species=species, rarity=rarity, eye=eye,
        hat=hat, shiny=shiny, stats=stats,
    )


# ---------------------------------------------------------------------------
# Name & personality generators
# ---------------------------------------------------------------------------


def generate_name(bones: CompanionBones) -> str:
    """Generate a cute name based on species and rarity."""
    seed = _fnv1a(bones.species + bones.rarity + bones.eye)
    rng = _mulberry32(seed)
    names = CUTE_NAMES.get(bones.species, ['Buddy'])
    return names[int(rng() * len(names))]


def generate_personality(bones: CompanionBones) -> str:
    """Generate a personality string based on species traits."""
    seed = _fnv1a(bones.species + bones.eye + str(bones.shiny))
    rng = _mulberry32(seed)
    return PERSONALITIES[int(rng() * len(PERSONALITIES))]


# ---------------------------------------------------------------------------
# Render functions
# ---------------------------------------------------------------------------


def render_sprite(bones: CompanionBones, frame: int = 0) -> str:
    """Render the ASCII sprite with eye and hat applied."""
    lines = list(SPRITES[bones.species])
    # Apply eyes
    lines = [line.replace('{E}', bones.eye) for line in lines]
    # Apply hat (replace blank line 0)
    if bones.hat != 'none' and lines[0].strip() == '':
        lines[0] = HAT_ART[bones.hat]
    # Drop blank line 0 if still empty
    if lines[0].strip() == '':
        lines = lines[1:]
    return '\n'.join(lines)


def render_compact(bones: CompanionBones) -> str:
    """One-line face for narrow terminals."""
    return COMPACT_FACES[bones.species].replace('{E}', bones.eye)


def render_stats_card(companion: Companion) -> str:
    """Formatted stats display with bar chart."""
    stars = RARITY_STARS[companion.rarity]
    shiny_tag = ' ✨SHINY✨' if companion.shiny else ''

    lines = [
        f'{companion.name} the {companion.species.title()}{shiny_tag}',
        f'{stars} ({companion.rarity})',
        f'"{companion.personality}"',
        '',
    ]
    for stat_name in STAT_NAMES:
        val = companion.stats[stat_name]
        bar_len = val // 5  # 0-20 chars
        bar = '\u2588' * bar_len + '\u2591' * (20 - bar_len)
        lines.append(f'  {stat_name:10s} {bar} {val}')

    return '\n'.join(lines)


# ---------------------------------------------------------------------------
# Command handler
# ---------------------------------------------------------------------------


def handle_buddy_command(arg: str, config_meta, console, state: dict) -> bool:
    """Handle /buddy commands. Returns True if handled."""
    from rich.panel import Panel  # noqa: F401
    from rich.text import Text  # noqa: F401

    # Get or create companion
    user_id = config_meta.get('user_id', None) or getpass.getuser()
    bones = roll_companion(user_id)

    # Check if hatched
    companion_data = state.get('companion')

    sub = arg.strip().lower()

    if sub == 'pet':
        if not companion_data:
            console.print('[dim]No companion yet. Type /buddy to hatch one![/]')
            return True
        name = companion_data.name if hasattr(companion_data, 'name') else companion_data.get('name', '?')
        console.print(f'[red]\u2665 \u2665 \u2665[/] {name} loves the attention! [red]\u2665 \u2665 \u2665[/]')
        return True

    if sub == 'stats':
        if not companion_data:
            console.print('[dim]No companion yet. Type /buddy to hatch one![/]')
            return True
        base = {k: v for k, v in bones.__dict__.items()}
        base['name'] = getattr(companion_data, 'name', '?')
        base['personality'] = getattr(companion_data, 'personality', '')
        base['hatched_at'] = getattr(companion_data, 'hatched_at', 0)
        comp = Companion(**base)
        rcolor = RARITY_COLORS[comp.rarity]
        stars = RARITY_STARS[comp.rarity]
        shiny_tag = ' \u2728SHINY\u2728' if comp.shiny else ''

        header = Text()
        header.append(comp.name, style='bold')
        header.append(f' the {comp.species.title()}{shiny_tag}')

        body_lines = [f'[{rcolor}]{stars}[/] ({comp.rarity})', f'[italic dim]"{comp.personality}"[/]', '']
        for stat_name in STAT_NAMES:
            val = comp.stats[stat_name]
            bar_len = val // 5
            bar = '\u2588' * bar_len + '\u2591' * (20 - bar_len)
            body_lines.append(f'  {stat_name:10s} [{rcolor}]{bar}[/] {val}')

        console.print(Panel('\n'.join(body_lines), title=str(header), border_style=rcolor))
        return True

    if sub == 'mute':
        state['companion_muted'] = not state.get('companion_muted', False)
        muted = state['companion_muted']
        console.print(f'[dim]Companion {"muted" if muted else "unmuted"}.[/]')
        return True

    if sub == '' or sub == 'show':
        if not companion_data:
            # Hatch!
            name = generate_name(bones)
            personality = generate_personality(bones)
            bones.name = name
            bones.personality = personality
            bones.hatched_at = time.time()
            companion_data = bones
            state['companion'] = bones

            sprite = render_sprite(bones)
            rcolor = RARITY_COLORS[bones.rarity]
            stars = RARITY_STARS[bones.rarity]
            shiny_tag = ' \u2728SHINY\u2728' if bones.shiny else ''

            console.print(f'\n[bold]An egg hatches...![/]\n')
            console.print(sprite)
            console.print(f'\n[bold]{name}[/] the [{rcolor}]{bones.species.title()}[/]{shiny_tag}')
            console.print(f'[{rcolor}]{stars}[/] ({bones.rarity})')
            console.print(f'[italic dim]"{personality}"[/]')
            console.print(f'\n[dim]Type /buddy stats to see stats, /buddy pet to pet.[/]')
            return True
        else:
            # Show existing companion
            name = getattr(companion_data, 'name', '?')
            personality = getattr(companion_data, 'personality', '')
            sprite = render_sprite(bones)
            rcolor = RARITY_COLORS[bones.rarity]
            stars = RARITY_STARS[bones.rarity]
            shiny_tag = ' \u2728SHINY\u2728' if bones.shiny else ''

            console.print(f'\n{sprite}')
            console.print(f'\n[bold]{name}[/] the [{rcolor}]{bones.species.title()}[/]{shiny_tag}')
            console.print(f'[{rcolor}]{stars}[/] ({bones.rarity})')
            console.print(f'[italic dim]"{personality}"[/]')
            return True

    console.print('[dim]Usage: /buddy [pet|stats|mute][/]')
    return True


# ---------------------------------------------------------------------------
# Integration hook
# ---------------------------------------------------------------------------

def get_personality_modifiers(companion: CompanionBones | Companion | None) -> dict[str, int]:
    """Export companion stats relevant to Auto-Tama as a dict.

    Returns CHAOS, PATIENCE, and WISDOM values (0-100).
    If no companion is provided, returns neutral defaults (50).
    """
    defaults = {"CHAOS": 50, "PATIENCE": 50, "WISDOM": 50}
    if companion is None:
        return defaults

    stats = getattr(companion, "stats", None)
    if not stats:
        return defaults

    return {
        "CHAOS": stats.get("CHAOS", 50),
        "PATIENCE": stats.get("PATIENCE", 50),
        "WISDOM": stats.get("WISDOM", 50),
    }


EXTRA_BUDDY_COMMANDS = {
    '/buddy': 'Your tamagotchi companion (pet, stats, mute)',
}
