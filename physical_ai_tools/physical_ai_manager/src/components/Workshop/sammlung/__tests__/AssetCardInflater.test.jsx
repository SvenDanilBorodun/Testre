/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The Sammlung card spike (spec WP5 Step 0): asset cards as custom flyout items
// in the REAL Blockly 12 flyout under jsdom. Every criterion (a)–(f) is a named
// test; cards ship only while all of them hold (else Plan B, with these tests
// rewritten against the Plan B items).

import { describe, it, expect, beforeAll, beforeEach, afterEach, vi } from 'vitest';
import * as Blockly from 'blockly/core';
import { BLOCKLY_TEST_INJECT_OPTIONS } from '../../__tests__/blocklyTestInject';
import 'blockly/blocks';
import * as De from 'blockly/msg/de';
import { buildToolbox, SAMMLUNG_TOOLBOX_IDS } from '../../blocks/toolbox';
import { registerTrajectoryBlocks } from '../../blocks/trajectories';
import { registerDestinationBlocks } from '../../blocks/destinations';
import { DE } from '../../blocks/messages_de';
import { createSammlungProvider } from '../provider';
import { registerSammlungCategories, SAMMLUNG_FLYOUT_MODE } from '../toolboxCategories';
import {
  ASSET_CARD_FLYOUT_TYPE,
  AssetCard,
  AssetCardInflater,
  cardTextMeasure,
  fitCardText,
  highlightAssetFor,
  layoutChips,
  registerAssetCardInflater,
} from '../AssetCardInflater';
import { registerDestinationSerializer } from '../destinationStore';
import { registerToolboxHeading } from '../ToolboxHeading';

// Blockly dispatches events via requestAnimationFrame(() => setTimeout(fireNow, 0)).
const flushEvents = async () => {
  await new Promise((resolve) => {
    if (typeof requestAnimationFrame === 'function') {
      requestAnimationFrame(() => { setTimeout(resolve, 0); });
    } else {
      setTimeout(resolve, 0);
    }
  });
  await new Promise((resolve) => { setTimeout(resolve, 0); });
};

const RECORDING = {
  id: '11111111-aaaa-4bbb-8ccc-000000000001',
  name: 'Greifen links',
  point_count: 105,
  duration_s: 4.2,
  fps: 25,
  robot_profile: 'omx_f',
  created_at: '2026-09-13T10:42:00Z',
};

// jsdom lays nothing out; Blockly sizes from the injection div and measures
// text with getBBox / getComputedTextLength, which jsdom lacks.
const realOffset = {
  width: Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'offsetWidth'),
  height: Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'offsetHeight'),
};

let host;
let ws;
let provider;
let dispatched;
let disposeSammlung;

beforeAll(() => {
  Blockly.setLocale(De);
  registerTrajectoryBlocks();
  registerDestinationBlocks();
  registerDestinationSerializer();
  registerAssetCardInflater();
  // buildToolbox() carries the two `heading` items: register them like
  // BlocklyWorkspace does (an unregistered kind is skipped with a warning).
  registerToolboxHeading();
});

beforeEach(() => {
  Object.defineProperty(HTMLElement.prototype, 'offsetWidth', {
    configurable: true, get() { return 800; },
  });
  Object.defineProperty(HTMLElement.prototype, 'offsetHeight', {
    configurable: true, get() { return 600; },
  });
  if (!SVGElement.prototype.getBBox) {
    SVGElement.prototype.getBBox = () => ({ x: 0, y: 0, width: 40, height: 16 });
  }
  if (!SVGElement.prototype.getComputedTextLength) {
    SVGElement.prototype.getComputedTextLength = () => 40;
  }
  host = document.createElement('div');
  document.body.appendChild(host);
  ws = Blockly.inject(host, { ...BLOCKLY_TEST_INJECT_OPTIONS, toolbox: buildToolbox() });
  dispatched = [];
  provider = createSammlungProvider({
    capabilities: { hardware: true, preview: true },
    robotType: 'omx_f',
    trajectories: { status: 'ready', items: [RECORDING] },
  });
  provider.setActionHandler((a) => dispatched.push(a));
  disposeSammlung = registerSammlungCategories(ws, { current: provider });
});

afterEach(() => {
  Blockly.Touch.clearTouchIdentifier();
  vi.restoreAllMocks();
  disposeSammlung();
  ws.dispose();
  host.remove();
  Object.defineProperty(HTMLElement.prototype, 'offsetWidth', realOffset.width);
  Object.defineProperty(HTMLElement.prototype, 'offsetHeight', realOffset.height);
});

function openCategory(id) {
  const toolbox = ws.getToolbox();
  toolbox.setSelectedItem(toolbox.getToolboxItemById(id));
  return ws.getFlyout();
}

function cardsOf(flyout) {
  return flyout.getContents()
    .filter((item) => item.getType() === ASSET_CARD_FLYOUT_TYPE)
    .map((item) => item.getElement());
}

function pointer(type, pointerId) {
  return new PointerEvent(type, { bubbles: true, cancelable: true, pointerId, pointerType: 'touch' });
}

function cardState(overrides = {}) {
  return {
    kind: ASSET_CARD_FLYOUT_TYPE,
    assetKind: 'pin',
    assetId: 'd_1',
    assetName: 'Ablage',
    title: 'Ablage',
    meta: 'x 182 · y −64 mm · Kamera',
    chips: [{ text: 'nicht benutzt', level: 'ok' }],
    canPreview: true,
    colour: '#f59e0b',
    gap: 4,
    ...overrides,
  };
}

describe('Sammlung asset cards in the real flyout (spike)', () => {
  it('ships as cards', () => {
    expect(SAMMLUNG_FLYOUT_MODE).toBe('cards');
  });

  it('(a) a Sammlung callback opens in the real flyout with a card item', () => {
    const flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    expect(flyout.isVisible()).toBe(true);
    const types = flyout.getContents().map((item) => item.getType());
    expect(types).toContain(ASSET_CARD_FLYOUT_TYPE);
    const [card] = cardsOf(flyout);
    expect(card).toBeInstanceOf(AssetCard);
    expect(card.getSvgRoot().getAttribute('aria-label'))
      .toBe(`Greifen links — 4,2 s · 105 Punkte`);
  });

  it('(b) the focus manager focuses a card and the flyout workspace finds it by id', () => {
    const flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    const [card] = cardsOf(flyout);
    Blockly.getFocusManager().focusNode(card);
    expect(document.activeElement).toBe(card.getFocusableElement());
    expect(flyout.getWorkspace().lookUpFocusableNode(card.getFocusableElement().id)).toBe(card);
  });

  it('(c) the flyout navigator steps between a card and its prefilled block', () => {
    const flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    const contents = flyout.getContents();
    const [card] = cardsOf(flyout);
    const cardIndex = contents.findIndex((item) => item.getElement() === card);
    // Raw policies return the FlyoutSeparator Blockly puts after every item;
    // only the Navigator skips separators, so the contract is asserted through it.
    expect(contents[cardIndex + 1].getType()).toBe('sep');
    const block = contents.slice(cardIndex + 1).map((item) => item.getElement())
      .find((el) => el instanceof Blockly.BlockSvg);
    expect(block.type).toBe('edubotics_replay_trajectory');
    expect(block.getFieldValue('NAME')).toBe('Greifen links');
    const navigator = flyout.getWorkspace().getNavigator();
    expect(navigator.getNextSibling(card)).toBe(block);
    expect(navigator.getPreviousSibling(block)).toBe(card);
    // The item before the card is the „1 von 16" status label.
    const status = contents[0].getElement();
    expect(status.getButtonText()).toBe('1 von 16');
    expect(navigator.getPreviousSibling(card)).toBe(status);
    expect(navigator.getFirstChild(card)).toBeNull();
    expect(navigator.getParent(card)).toBeNull();
  });

  it('(d) ▶ dispatches one preview without a flyout gesture; the body dispatches manage', async () => {
    const flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    const [card] = cardsOf(flyout);
    const gestureSpy = vi.spyOn(ws, 'getGesture');
    const play = card.getSvgRoot().querySelector('[role="button"][aria-label="Im Simulator ansehen"]');
    play.dispatchEvent(pointer('pointerdown', 7));
    play.dispatchEvent(pointer('pointerup', 7));
    await flushEvents();
    expect(dispatched).toEqual([{
      type: 'preview',
      asset: { kind: 'recording', id: RECORDING.id, name: 'Greifen links', robotProfile: 'omx_f' },
    }]);
    expect(gestureSpy).not.toHaveBeenCalled();
    // A body click: pointerdown starts a flyout gesture (the flyout scrolls by
    // drag, like a FlyoutButton), pointerup cancels it and opens „Verwalten".
    const body = card.getSvgRoot().querySelector('rect');
    body.dispatchEvent(pointer('pointerdown', 7));
    expect(gestureSpy).toHaveBeenCalled();
    body.dispatchEvent(pointer('pointerup', 7));
    await flushEvents();
    expect(dispatched[1]).toEqual({ type: 'manage', tab: 'aufnahmen', focusId: 'Greifen links' });
    const manage = card.getSvgRoot().querySelector('[role="button"][aria-label="Verwalten"]');
    manage.dispatchEvent(pointer('pointerdown', 7));
    manage.dispatchEvent(pointer('pointerup', 7));
    expect(dispatched).toHaveLength(3);
    expect(dispatched[2]).toEqual({ type: 'manage', tab: 'aufnahmen', focusId: 'Greifen links' });
  });

  it('(e) re-populating disposes every card and its bindings; hide and clearSelection keep them', () => {
    const toolbox = ws.getToolbox();
    let flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    let [card] = cardsOf(flyout);
    let dispose = vi.spyOn(card, 'dispose');
    flyout.hide();
    toolbox.clearSelection();
    expect(dispose).not.toHaveBeenCalled();

    const unbind = vi.spyOn(Blockly.browserEvents, 'unbind');
    flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    expect(dispose).toHaveBeenCalledTimes(1);
    expect(card.getSvgRoot().isConnected).toBe(false);
    [card] = cardsOf(flyout);
    const bindings = card.bindings.slice();
    expect(bindings).toHaveLength(6);
    dispose = vi.spyOn(card, 'dispose');
    unbind.mockClear();
    ws.refreshToolboxSelection();
    expect(dispose).toHaveBeenCalledTimes(1);
    for (const data of bindings) expect(unbind).toHaveBeenCalledWith(data);
    unbind.mockRestore();
  });

  it('(e) a card registers nothing outside its own SVG subtree', () => {
    const flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    const docAdd = vi.spyOn(document, 'addEventListener');
    const winAdd = vi.spyOn(window, 'addEventListener');
    const subscribe = vi.spyOn(provider, 'subscribe');
    const bind = vi.spyOn(Blockly.browserEvents, 'conditionalBind');
    const item = new AssetCardInflater().load(cardState(), flyout);
    const card = item.getElement();
    expect(docAdd).not.toHaveBeenCalled();
    expect(winAdd).not.toHaveBeenCalled();
    expect(subscribe).not.toHaveBeenCalled();
    for (const [node] of bind.mock.calls) expect(card.getSvgRoot().contains(node)).toBe(true);
    card.dispose();
    [docAdd, winAdd, subscribe, bind].forEach((spy) => spy.mockRestore());
  });

  it('(f) a ▶ tap does not capture the touch identifier', () => {
    const flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    const [card] = cardsOf(flyout);
    const gestureSpy = vi.spyOn(ws, 'getGesture').mockReturnValue(null);
    const play = card.getSvgRoot().querySelector('[role="button"][aria-label="Im Simulator ansehen"]');
    play.dispatchEvent(pointer('pointerdown', 31));
    play.dispatchEvent(pointer('pointerup', 31));
    expect(dispatched.map((a) => a.type)).toEqual(['preview']);
    ws.getSvgGroup().dispatchEvent(pointer('pointerdown', 32));
    expect(gestureSpy).toHaveBeenCalledTimes(1);

    // Control: the naive binding (default capture + stopPropagation) leaves
    // id 41 held, and the editor then ignores the next pointer.
    Blockly.Touch.clearTouchIdentifier();
    gestureSpy.mockClear();
    const naive = Blockly.utils.dom.createSvgElement('g', {}, card.getSvgRoot());
    const data = Blockly.browserEvents.conditionalBind(naive, 'pointerdown', null, (e) => e.stopPropagation());
    naive.dispatchEvent(pointer('pointerdown', 41));
    ws.getSvgGroup().dispatchEvent(pointer('pointerdown', 42));
    expect(gestureSpy).not.toHaveBeenCalled();
    Blockly.browserEvents.unbind(data);
  });
});

describe('AssetCardInflater', () => {
  it('is registered under the card type', () => {
    expect(Blockly.registry.getClass(Blockly.registry.Type.FLYOUT_INFLATER, ASSET_CARD_FLYOUT_TYPE))
      .toBe(AssetCardInflater);
    expect(() => registerAssetCardInflater()).not.toThrow();
  });

  it('load returns a FlyoutItem of the card type; gapForItem honours state.gap; disposeItem removes the SVG', () => {
    const flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    const inflater = new AssetCardInflater();
    const item = inflater.load(cardState(), flyout);
    expect(item).toBeInstanceOf(Blockly.FlyoutItem);
    expect(item.getType()).toBe(ASSET_CARD_FLYOUT_TYPE);
    expect(inflater.getType()).toBe(ASSET_CARD_FLYOUT_TYPE);
    expect(inflater.gapForItem({ gap: 4 }, 24)).toBe(4);
    expect(inflater.gapForItem({}, 24)).toBe(24);
    const root = item.getElement().getSvgRoot();
    expect(root.isConnected).toBe(true);
    inflater.disposeItem(item);
    expect(root.isConnected).toBe(false);
  });

  it('hovering a Ziel/Position/Variable card highlights its marker; leaving clears it', () => {
    const flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    const inflater = new AssetCardInflater();
    const pin = inflater.load(cardState(), flyout).getElement();
    dispatched.length = 0;
    pin.getSvgRoot().dispatchEvent(new PointerEvent('pointerenter', { pointerId: 3 }));
    expect(dispatched).toEqual([{ type: 'highlight', asset: { kind: 'pin', id: 'd_1' } }]);
    pin.getSvgRoot().dispatchEvent(new PointerEvent('pointerleave', { pointerId: 3 }));
    expect(dispatched[1]).toEqual({ type: 'highlight', asset: null });
    // A variable marker is keyed by NAME (markers.js `var:<name>`).
    const variable = inflater.load(cardState({ assetKind: 'variable', assetId: 'Xy9=', assetName: 'Punkt' }), flyout)
      .getElement();
    variable.getSvgRoot().dispatchEvent(new PointerEvent('pointerenter', { pointerId: 3 }));
    expect(dispatched[2]).toEqual({ type: 'highlight', asset: { kind: 'variable', id: 'var:Punkt' } });
    // Disposed under the pointer (a flyout re-populate): the highlight is dropped.
    variable.dispose();
    expect(dispatched[3]).toEqual({ type: 'highlight', asset: null });
    // A recording card has no marker: hover dispatches nothing.
    const recording = inflater.load(cardState({ assetKind: 'recording', assetName: 'Greifen' }), flyout).getElement();
    recording.getSvgRoot().dispatchEvent(new PointerEvent('pointerenter', { pointerId: 3 }));
    expect(dispatched).toHaveLength(4);
    pin.dispose();
    recording.dispose();
    expect(dispatched).toHaveLength(4);
    expect(highlightAssetFor({ assetKind: 'programPin', assetId: 'b1' })).toBeNull();
  });

  it('draws its play and more controls as icon SVG (no text glyph), greyed when disabled', () => {
    const flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    const inflater = new AssetCardInflater();
    const card = inflater.load(cardState(), flyout).getElement();
    const play = card.getSvgRoot().querySelector(`[role="button"][aria-label="${DE.PREVIEW_START}"]`);
    const manage = card.getSvgRoot().querySelector(`[role="button"][aria-label="${DE.CARD_MANAGE}"]`);
    const playIcon = play.querySelector('g[data-icon="play"]');
    expect(playIcon).not.toBeNull();
    expect(playIcon.querySelector('polygon').getAttribute('points')).toBe('6 3 20 12 6 21 6 3');
    expect(playIcon.getAttribute('stroke')).toBe('#374151');
    // A media control: filled in its stroke colour (review round 1, B2).
    expect(playIcon.getAttribute('fill')).toBe('#374151');
    expect(playIcon.getAttribute('transform')).toBe(`translate(8,8) scale(${16 / 24})`);
    expect(manage.querySelector('g[data-icon="more"]').querySelectorAll('circle')).toHaveLength(3);
    expect(play.querySelector('text')).toBeNull();
    expect(manage.querySelector('text')).toBeNull();
    card.dispose();
    const pending = inflater.load(cardState({ previewPending: true }), flyout).getElement();
    const greyed = pending.getSvgRoot().querySelector(`[role="button"][aria-label="${DE.PREVIEW_START}"]`);
    expect(greyed.querySelector('g[data-icon="play"]').getAttribute('stroke')).toBe('#9ca3af');
    expect(greyed.querySelector('g[data-icon="play"]').getAttribute('fill')).toBe('#9ca3af');
    pending.dispose();
  });

  it('draws no ▶ when the asset cannot be previewed, and sizes by chips', () => {
    const flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    const card = new AssetCardInflater().load(cardState({ canPreview: false, chips: [] }), flyout).getElement();
    expect(card.getSvgRoot().querySelector(`[aria-label="${DE.PREVIEW_START}"]`)).toBeNull();
    expect(card.getSvgRoot().querySelector(`[aria-label="${DE.CARD_MANAGE}"]`)).not.toBeNull();
    expect(card.getBoundingRectangle().getHeight()).toBe(46);
    card.moveBy(10, 20);
    expect(card.getBoundingRectangle()).toMatchObject({ top: 20, left: 10, right: 250, bottom: 66 });
    card.dispose();
  });

  it('wraps chips to another row rather than dropping the last (most serious) ones', () => {
    const flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    const chips = [
      { text: '3× benutzt', level: 'ok' },
      { text: '3 Versionen', level: 'warn' },
      { text: 'anderer Roboter', level: 'bad' },
      { text: 'im Simulator abgelehnt', level: 'bad' },
    ];
    const card = new AssetCardInflater().load(cardState({ chips }), flyout).getElement();
    const texts = Array.from(card.getSvgRoot().querySelectorAll('text')).map((t) => t.textContent);
    for (const c of chips) expect(texts).toContain(c.text);
    const rows = new Set(layoutChips(chips).map((p) => p.row));
    expect(rows.size).toBeGreaterThan(1);
    expect(card.getBoundingRectangle().getHeight()).toBe(46 + 20 * rows.size);
    for (const p of layoutChips(chips)) expect(p.x + p.width).toBeLessThanOrEqual(232);
    card.dispose();
  });
});

// Owner decision 2026-09-15 (B1): until the leader-status bridge has answered
// once, WorkshopPage pushes `capabilities.previewPending` and every sim-run ▶ is
// drawn disabled with „Roboterstatus wird geprüft …"; the answer re-populates the
// open flyout with an enabled ▶.
describe('Sammlung cards — ▶ waits for the first leader-status answer', () => {
  const playOf = (card) => card.getSvgRoot().querySelector(`[role="button"][aria-label="${DE.PREVIEW_START}"]`);
  const titleOf = (el) => {
    const t = Array.from(el.childNodes).find((n) => n.nodeName.toLowerCase() === 'title');
    return t ? t.textContent : null;
  };
  const tap = (el, id) => {
    el.dispatchEvent(pointer('pointerdown', id));
    el.dispatchEvent(pointer('pointerup', id));
  };

  it('pending: ▶ is aria-disabled with the German hint and dispatches nothing; the answer re-enables it', async () => {
    provider.setSnapshot({ capabilities: { previewPending: true } });
    let flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    let [card] = cardsOf(flyout);
    let play = playOf(card);
    expect(play).not.toBeNull();
    expect(play.getAttribute('aria-disabled')).toBe('true');
    expect(titleOf(play)).toBe('Roboterstatus wird geprüft …');
    expect(titleOf(play)).toBe(DE.PREVIEW_BLOCK_LEADER_PENDING);
    const gestureSpy = vi.spyOn(ws, 'getGesture');
    dispatched.length = 0;
    tap(play, 51);
    await flushEvents();
    expect(dispatched).toEqual([]);
    expect(gestureSpy).not.toHaveBeenCalled();

    // The bridge answers: the page pushes previewPending false and the open
    // flyout re-populates (coalesced, REFRESH_DEBOUNCE_MS).
    provider.setSnapshot({ capabilities: { previewPending: false } });
    await new Promise((r) => { setTimeout(r, 250); });
    flyout = ws.getFlyout();
    [card] = cardsOf(flyout);
    play = playOf(card);
    expect(play.getAttribute('aria-disabled')).toBeNull();
    // Enabled: its tooltip is its label.
    expect(titleOf(play)).toBe(DE.PREVIEW_START);
    tap(play, 52);
    await flushEvents();
    expect(dispatched).toEqual([{
      type: 'preview',
      asset: { kind: 'recording', id: RECORDING.id, name: 'Greifen links', robotProfile: 'omx_f' },
    }]);
  });

  it('pending applies to Ziel and Position cards too; not pending leaves the card unchanged', () => {
    const flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    const inflater = new AssetCardInflater();
    for (const assetKind of ['pin', 'pose', 'recording']) {
      const pending = inflater.load(cardState({ assetKind, previewPending: true }), flyout).getElement();
      expect(playOf(pending).getAttribute('aria-disabled')).toBe('true');
      expect(titleOf(playOf(pending))).toBe(DE.PREVIEW_BLOCK_LEADER_PENDING);
      pending.dispose();
    }
    const ready = inflater.load(cardState(), flyout).getElement();
    expect(playOf(ready).getAttribute('aria-disabled')).toBeNull();
    expect(titleOf(playOf(ready))).toBe(DE.PREVIEW_START);
    ready.dispose();
    // No ▶ at all stays no ▶ at all.
    const none = inflater.load(cardState({ canPreview: false, previewPending: true }), flyout).getElement();
    expect(playOf(none)).toBeNull();
    none.dispose();
  });
});

// Owner decisions D + m-g: 32-px controls with tooltips, the grey „nicht
// benutzt" chip, and a title that fits left of the controls.
describe('Sammlung cards — controls, chips, fitted text', () => {
  const titleOf = (el) => {
    const t = Array.from(el.childNodes).find((n) => n.nodeName.toLowerCase() === 'title');
    return t ? t.textContent : null;
  };

  it('the play and more controls are 32 × 32 at x 168 / 204, each with its tooltip', () => {
    const flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    const card = new AssetCardInflater().load(cardState(), flyout).getElement();
    const play = card.getSvgRoot().querySelector(`[role="button"][aria-label="${DE.PREVIEW_START}"]`);
    const manage = card.getSvgRoot().querySelector(`[role="button"][aria-label="${DE.CARD_MANAGE}"]`);
    expect(play.getAttribute('transform')).toBe('translate(168,7)');
    expect(manage.getAttribute('transform')).toBe('translate(204,7)');
    for (const control of [play, manage]) {
      const rect = control.querySelector('rect');
      expect(rect.getAttribute('width')).toBe('32');
      expect(rect.getAttribute('height')).toBe('32');
    }
    expect(titleOf(play)).toBe(DE.PREVIEW_START);
    expect(titleOf(manage)).toBe(DE.CARD_MANAGE);
    card.dispose();
  });

  it('„nicht benutzt" is the grey muted chip; the first chip row sits at y 48', () => {
    const flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    const card = new AssetCardInflater()
      .load(cardState({ chips: [{ text: DE.CHIP_UNUSED, level: 'muted' }] }), flyout).getElement();
    const chipRect = Array.from(card.getSvgRoot().children)
      .find((el) => el.tagName.toLowerCase() === 'rect' && el.getAttribute('rx') === '8');
    expect(chipRect.getAttribute('fill')).toBe('#f3f4f6');
    expect(chipRect.getAttribute('y')).toBe('48');
    const chipText = Array.from(card.getSvgRoot().querySelectorAll('text'))
      .find((t) => t.textContent === DE.CHIP_UNUSED);
    expect(chipText.getAttribute('fill')).toBe('#4b5563');
    expect(card.getBoundingRectangle().getHeight()).toBe(66);
    card.dispose();
  });

  it('fitCardText: unchanged when it fits (exactly too), else the longest prefix + „…"', () => {
    const measure = (t) => t.length * 10;
    const fifteen = 'ABCDEFGHIJKLMNO';
    expect(fitCardText(fifteen, 150, measure)).toBe(fifteen);
    const forty = 'A'.repeat(40);
    const cut = fitCardText(forty, 150, measure);
    expect(cut).toBe(`${'A'.repeat(14)}…`);
    expect(measure(cut)).toBeLessThanOrEqual(150);
    // A trailing space is never left before „…".
    expect(fitCardText(`${'A'.repeat(13)} BBBBBBBBBB`, 150, measure)).toBe(`${'A'.repeat(13)}…`);
    expect(fitCardText('', 150, measure)).toBe('');
    // Code points, not UTF-16 units.
    expect(fitCardText('ÄÖÜäöüß'.repeat(4), 60, measure)).toBe('ÄÖÜäö…');
  });

  it('cardTextMeasure: without OffscreenCanvas (jsdom) 0.95 × the font size per character', () => {
    expect(typeof OffscreenCanvas).toBe('undefined');
    expect(cardTextMeasure(600, 13)('Ablage')).toBeCloseTo(6 * 0.95 * 13);
  });

  it('a long title is cut left of the play control and its full text is the card\'s first-child <title>', () => {
    const flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    const long = 'Eine Bewegung mit einem sehr langen Namen';
    const card = new AssetCardInflater()
      .load(cardState({ assetName: long, title: long, meta: '' }), flyout).getElement();
    const root = card.getSvgRoot();
    expect(root.firstChild.nodeName.toLowerCase()).toBe('title');
    expect(root.firstChild.textContent).toBe(long);
    expect(root.getAttribute('aria-label')).toBe(long);
    const drawn = root.querySelector('text').textContent;
    expect(drawn.endsWith('…')).toBe(true);
    expect(long.startsWith(drawn.slice(0, -1))).toBe(true);
    // The room with a play control: 168 − 6 − 12 = 150 px at the jsdom estimate.
    const measure = cardTextMeasure(600, 13);
    expect(measure(drawn)).toBeLessThanOrEqual(150);
    expect(drawn).toBe(fitCardText(long, 150, measure));
    card.dispose();
  });

  it('without a play control the title has 186 px', () => {
    const flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    const long = 'Eine Bewegung mit einem sehr langen Namen';
    const card = new AssetCardInflater()
      .load(cardState({ assetName: long, title: long, canPreview: false }), flyout).getElement();
    const measure = cardTextMeasure(600, 13);
    const drawn = card.getSvgRoot().querySelector('text').textContent;
    expect(drawn).toBe(fitCardText(long, 186, measure));
    expect(drawn.length).toBeGreaterThan(fitCardText(long, 150, measure).length);
    card.dispose();
  });

  it('a short title is drawn as it is, without „…"', () => {
    const flyout = openCategory(SAMMLUNG_TOOLBOX_IDS.AUFNAHMEN);
    const card = new AssetCardInflater().load(cardState(), flyout).getElement();
    expect(card.getSvgRoot().querySelector('text').textContent).toBe('Ablage');
    card.dispose();
  });
});
