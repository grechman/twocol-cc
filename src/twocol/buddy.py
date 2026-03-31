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

SALT = 'friend-2026-401'

SPECIES = [
    'duck', 'goose', 'blob', 'cat', 'dragon', 'octopus', 'owl', 'penguin',
    'turtle', 'snail', 'ghost', 'axolotl', 'capybara', 'cactus', 'robot',
    'rabbit', 'mushroom', 'chonk',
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
    'duck': [
        '            ',
        '    __      ',
        '  <({E} )___  ',
        '   (  ._>   ',
        '    `--\'    ',
    ],
    'goose': [
        '            ',
        '     ({E}>    ',
        '     ||     ',
        '   _(__)_   ',
        '    ^^^^    ',
    ],
    'blob': [
        '            ',
        '   .----.   ',
        '  ( {E}  {E} )  ',
        '  (      )  ',
        '   `----\'   ',
    ],
    'cat': [
        '            ',
        '   /\\_/\\    ',
        '  ( {E}   {E})  ',
        '  (  w  )   ',
        '  (")_(")   ',
    ],
    'dragon': [
        '            ',
        '  /^\\  /^\\  ',
        ' <  {E}  {E}  > ',
        ' (   ~~   ) ',
        '  `-vvvv-\'  ',
    ],
    'octopus': [
        '            ',
        '   .----.   ',
        '  ( {E}  {E} )  ',
        '  (______)  ',
        '  /\\/\\/\\/\\  ',
    ],
    'owl': [
        '            ',
        '   /\\  /\\   ',
        '  (({E})({E}))  ',
        '  (  ><  )  ',
        '   `----\'   ',
    ],
    'penguin': [
        '            ',
        '  .---.     ',
        '  ({E}>{E})     ',
        ' /(   )\\    ',
        '  `---\'     ',
    ],
    'turtle': [
        '            ',
        '   _,--._   ',
        '  ( {E}  {E} )  ',
        ' /[______]\\ ',
        '  ``    ``  ',
    ],
    'snail': [
        '            ',
        ' {E}    .--.  ',
        '  \\  ( @ )  ',
        '   \\_`--\'   ',
        '  ~~~~~~~   ',
    ],
    'ghost': [
        '            ',
        '   .----.   ',
        '  / {E}  {E} \\  ',
        '  |      |  ',
        '  ~`~``~`~  ',
    ],
    'axolotl': [
        '            ',
        '}~(______)~{',
        '}~({E} .. {E})~{',
        '  ( .--. )  ',
        '  (_/  \\_)  ',
    ],
    'capybara': [
        '            ',
        '  n______n  ',
        ' ( {E}    {E} ) ',
        ' (   oo   ) ',
        '  `------\'  ',
    ],
    'cactus': [
        '            ',
        ' n  ____  n ',
        ' | |{E}  {E}| | ',
        ' |_|    |_| ',
        '   |    |   ',
    ],
    'robot': [
        '            ',
        '   .[||].   ',
        '  [ {E}  {E} ]  ',
        '  [ ==== ]  ',
        '  `------\'  ',
    ],
    'rabbit': [
        '            ',
        '   (\\__/)   ',
        '  ( {E}  {E} )  ',
        ' =(  ..  )= ',
        '  (")__(")  ',
    ],
    'mushroom': [
        '            ',
        ' .-o-OO-o-. ',
        '(__________)',
        '   |{E}  {E}|   ',
        '   |____|   ',
    ],
    'chonk': [
        '            ',
        '  /\\    /\\  ',
        ' ( {E}    {E} ) ',
        ' (   ..   ) ',
        '  `------\'  ',
    ],
}

COMPACT_FACES = {
    'duck': '({E}>', 'goose': '({E}>', 'blob': '({E}{E})', 'cat': '={E}w{E}=',
    'dragon': '<{E}~{E}>', 'octopus': '~({E}{E})~', 'owl': '({E})({E})', 'penguin': '({E}>)',
    'turtle': '[{E}_{E}]', 'snail': '{E}(@)', 'ghost': '/{E}{E}\\', 'axolotl': '}{E}.{E}{',
    'capybara': '({E}oo{E})', 'cactus': '|{E}  {E}|', 'robot': '[{E}{E}]', 'rabbit': '({E}..{E})',
    'mushroom': '|{E}  {E}|', 'chonk': '({E}.{E})',
}

# ---------------------------------------------------------------------------
# Name & personality generation
# ---------------------------------------------------------------------------

CUTE_NAMES: dict[str, list[str]] = {
    'duck': ['Quackers', 'Waddle', 'Duckie', 'Pebble', 'Sunny'],
    'goose': ['Honkers', 'Goosie', 'Maverick', 'Flaps', 'Gander'],
    'blob': ['Blobby', 'Goop', 'Squish', 'Puddle', 'Jelly'],
    'cat': ['Whiskers', 'Mittens', 'Shadow', 'Luna', 'Mochi'],
    'dragon': ['Ember', 'Scales', 'Pyro', 'Drako', 'Cinder'],
    'octopus': ['Inky', 'Tentacles', 'Bubbles', 'Squidward', 'Coral'],
    'owl': ['Hootie', 'Wisdom', 'Owlbert', 'Twit', 'Sage'],
    'penguin': ['Tux', 'Waddles', 'Flipper', 'Chilly', 'Pip'],
    'turtle': ['Shelly', 'Turbo', 'Tank', 'Mossy', 'Slowpoke'],
    'snail': ['Slider', 'Slimey', 'Sheldon', 'Spiral', 'Trail'],
    'ghost': ['Boo', 'Casper', 'Phantom', 'Spooky', 'Wisp'],
    'axolotl': ['Axel', 'Lotl', 'Gills', 'Pinky', 'Frilly'],
    'capybara': ['Capy', 'Chonk', 'Biscuit', 'Nugget', 'Bean'],
    'cactus': ['Spike', 'Prickles', 'Sandy', 'Needles', 'Verde'],
    'robot': ['Beep', 'Boop', 'Circuit', 'Sparky', 'Bolt'],
    'rabbit': ['Bunbun', 'Floppy', 'Clover', 'Thumper', 'Cotton'],
    'mushroom': ['Shroom', 'Spore', 'Truffle', 'Toadie', 'Funghi'],
    'chonk': ['Chonkers', 'Chubby', 'Thicc', 'Plump', 'Hefty'],
}

PERSONALITIES = [
    'cheerful and always optimistic',
    'sarcastic but means well',
    'sleepy and philosophical',
    'hyperactive and curious',
    'grumpy but secretly caring',
    'mysterious and cryptic',
    'enthusiastic about everything',
    'calm and collected',
    'dramatic and theatrical',
    'mischievous troublemaker',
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

EXTRA_BUDDY_COMMANDS = {
    '/buddy': 'Your tamagotchi companion (pet, stats, mute)',
}
