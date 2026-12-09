// decision-source-sha256: 9a50a2ed285f5a21505314682742d9da464de2127bdc995529f0ec46d03d7a98
"use strict";
var StrongholdDecision = (() => {
  var __defProp = Object.defineProperty;
  var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
  var __getOwnPropNames = Object.getOwnPropertyNames;
  var __hasOwnProp = Object.prototype.hasOwnProperty;
  var __export = (target, all) => {
    for (var name in all)
      __defProp(target, name, { get: all[name], enumerable: true });
  };
  var __copyProps = (to, from, except, desc) => {
    if (from && typeof from === "object" || typeof from === "function") {
      for (let key of __getOwnPropNames(from))
        if (!__hasOwnProp.call(to, key) && key !== except)
          __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
    }
    return to;
  };
  var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);

  // src/ui/src/lib/openShopDecision.ts
  var openShopDecision_exports = {};
  __export(openShopDecision_exports, {
    openShopDecision: () => openShopDecision,
    pressureMove: () => pressureMove
  });

  // src/ui/src/lib/strategyRefresh.ts
  function strategyRefresh(strategyId, facts, deployedNames, operators) {
    const deployed = deployedNames === null ? null : [...deployedNames].map((name) => operators.find((item) => item.name === name));
    const siracusaCount = deployed === null || deployed.some((item) => !item) ? null : deployed.filter((item) => item && [...item.core, ...item.extra].includes("siracusa")).length;
    const refund = strategyId === "band_siracusa" && facts.confirmedRoundRefreshes === 0 && siracusaCount !== null && siracusaCount < 6 ? 1 : 0;
    const note = strategyId === "band_siracusa" ? refund ? "\u91CF\u4F53\u88C1\u8863\uFF1A\u672C\u8F6E\u9996\u6B21\u4E3B\u52A8\u5237\u65B0\u8FD4\u8FD8 1 \u8D44\u91D1\u3002" : (facts.observedRoundRefreshes ?? 0) > 0 ? "" : facts.confirmedRoundRefreshes == null || siracusaCount == null ? "\u91CF\u4F53\u88C1\u8863\uFF1A\u9996\u6B21\u5237\u65B0\u6B21\u6570\u6216\u573A\u4E0A\u4EBA\u6570\u672A\u6838\u5B9E\uFF0C\u8FD4\u8FD8\u672A\u8BA1\u5165\u4F59\u989D\u3002" : "" : strategyId === "band_bond" && facts.confirmedRoundRefreshes === 3 ? "\u56E2\u4F19\u884C\u52A8\uFF1A\u8FD9\u662F\u672C\u8F6E\u7B2C 4 \u6B21\u4E3B\u52A8\u5237\u65B0\uFF0C\u968F\u540E\u83B7\u5F97\u4E00\u540D\u4E0D\u9AD8\u4E8E\u5F53\u524D\u672C\u6570\u7684\u53D9\u62C9\u53E4\u5E72\u5458\uFF1B\u5177\u4F53\u662F\u8C01\u672A\u77E5\u3002" : "";
    return { refund, note };
  }

  // src/ui/src/lib/shopRuleContext.ts
  function countsBenchForCovenant(id) {
    return id === "visi" || id === "mira" || id === "invest";
  }
  function promotionAcquireNote(operator) {
    if (!operator) return "";
    const hasAcquire = (traits) => traits?.some((trait) => trait.text.includes("\u83B7\u5F97\u65F6")) ?? false;
    const initial = hasAcquire(operator.normal);
    const elite = hasAcquire(operator.elite);
    if (!initial && !elite) return "";
    return `\u664B\u5347\u65F6${initial ? "\u7B2C\u4E09\u5F20\u521D\u59CB\u5E72\u5458\u7684\u300C\u83B7\u5F97\u65F6\u300D\u4E0D\u89E6\u53D1" : ""}${initial && elite ? "\uFF0C" : ""}${elite ? "\u7CBE\u9510\u7684\u300C\u83B7\u5F97\u65F6\u300D\u4F1A\u89E6\u53D1" : ""}\u3002`;
  }

  // src/ui/src/lib/promotionRules.ts
  function copiesNeededForPromotion(name) {
    return name === "\u661F\u6781" ? 2 : 3;
  }

  // src/ui/src/lib/shopCapacity.ts
  function confirmedNoPromotionPair(field, round) {
    if (!field || field.round !== round || field.units.length === 0 || field.units.some((unit) => !unit.operator || unit.elite == null || unit.status === "pending" || unit.status === "unknown")) return false;
    const copies = /* @__PURE__ */ new Map();
    for (const unit of field.units) {
      if (unit.elite === false)
        copies.set(unit.operator, (copies.get(unit.operator) ?? 0) + 1);
    }
    return ![...copies].some(([name, count]) => count >= copiesNeededForPromotion(name) - 1);
  }

  // src/ui/src/lib/openShopDecision.ts
  function pressureMove(round, facts, placement) {
    const hp = facts?.previousHp;
    if (facts?.round !== round || !hp || hp.round !== round - 1 || !placement?.ready || !Number.isInteger(hp.before) || !Number.isInteger(hp.after) || hp.after <= 0 || hp.before <= hp.after) return null;
    return { title: placement.title, note: `\u76F8\u90BB\u4F11\u6574\u671F\u8840\u91CF\u4ECE ${hp.before} \u964D\u81F3 ${hp.after}\u3002${placement.note}` };
  }
  function openShopDecision(e, facts, field, operators, covenants, blockedBonds, placement, miracleTier = null, strategyId = null) {
    if (!facts || facts.targetLineupId != null || facts.round !== e.round)
      return { missing: ["\u6253\u5F00\u672C\u56DE\u5408\u5546\u5E97\uFF0C\u7B49\u8D27\u67B6\u4E0A\u7684\u5546\u54C1\u3001\u4EF7\u683C\u548C\u683C\u4F4D\u8BFB\u5168\u3002"], choices: [] };
    const missing = [];
    if (!facts.shelfComplete || !facts.visibleOffers) missing.push("\u9700\u8981\u8BFB\u5168\u672C\u5E97\u5404\u683C\u7684\u5546\u54C1\u3001\u552E\u4EF7\u548C\u552E\u51FA\u72B6\u6001\u3002");
    if (facts.money == null || facts.money !== e.money) missing.push("\u9700\u8981\u4E0E\u8D27\u67B6\u540C\u4E00\u753B\u9762\u7684\u8D44\u91D1\u8BFB\u6570\u3002");
    const rosterMissing = !facts.rosterFresh || field?.round !== e.round || facts.benchFull == null || !!field?.units.some((unit) => !unit.operator || unit.status === "pending" || unit.status === "unknown");
    if (rosterMissing)
      missing.push("\u9700\u8981\u672C\u56DE\u5408\u573A\u4E0A\u4E0E\u5907\u6218\u533A\u7684\u5E72\u5458\u8EAB\u4EFD\u548C\u7A7A\u4F4D\u3002");
    if (e.level == null || e.level < 1 || e.level > 6 || e.level < 6 && (e.upgradeCost == null || e.upgradeCost < 0)) missing.push("\u9700\u8981\u5F53\u524D\u8C03\u5EA6\u4E2D\u5FC3\u7B49\u7EA7\u548C\u5347\u7EA7\u8D39\u7528\u3002");
    if (missing.length || !field) return { missing, choices: [], readField: rosterMissing && missing.length === 1 };
    const choices = [];
    const units = field.units;
    const boardNames = new Set(units.filter((u) => u.zone === "board").map((u) => u.operator));
    const heldNames = new Set(units.map((u) => u.operator));
    const firstUnit = units.length === 0;
    const canBlock = (op) => op?.position === "\u8FD1\u6218" && (op.blockCount ?? 0) > 0;
    const openingSecond = facts.confirmedOpeningSecond === true && e.round === 1 && units.length === 1 && units[0].zone === "bench";
    const firstOpeningOp = openingSecond ? operators.find((op) => op.name === units[0].operator) : null;
    const preservesInterest = (cost) => e.rule !== "carry" || e.money < 5 || e.money - cost >= 5;
    const available = facts.visibleOffers.flatMap((offer) => {
      const op = operators.find((item) => item.name === offer.name);
      return offer.affordable && offer.price >= 0 && offer.price <= e.money && op && !op.obtain ? [{ offer, op }] : [];
    });
    if (openingSecond && !canBlock(firstOpeningOp) && !available.some(({ op }) => op.name !== firstOpeningOp?.name && canBlock(op)))
      return { missing: ["\u9996\u8F6E\u7B2C\u4E8C\u5F20\u8FD8\u7F3A\u5DF2\u786E\u8BA4\u80FD\u963B\u6321\u7684\u8FD1\u6218\u5E72\u5458\uFF1B\u4EA4\u56DE\u6E38\u620F\u539F\u6709\u9009\u724C\u6D41\u7A0B\u3002"], choices: [] };
    if (firstUnit && facts.benchFull === false) {
      const pairs = available.flatMap((a, i) => available.slice(i + 1).flatMap((b) => {
        const total = a.offer.price + b.offer.price;
        if (a.op.name === b.op.name || total > e.money || !preservesInterest(total)) return [];
        const shared = covenants.filter((c) => !blockedBonds.has(c.id) && c.thresholds.includes(2) && [...a.op.core, ...a.op.extra].includes(c.id) && [...b.op.core, ...b.op.extra].includes(c.id));
        if (!shared.length) return [];
        const breadth = (op) => new Set([...op.core, ...op.extra].filter((id) => !blockedBonds.has(id))).size;
        const [first, second] = canBlock(a.op) !== canBlock(b.op) ? canBlock(a.op) ? [a, b] : [b, a] : breadth(a.op) > breadth(b.op) ? [a, b] : breadth(b.op) > breadth(a.op) ? [b, a] : a.offer.shopSlot < b.offer.shopSlot ? [a, b] : [b, a];
        return [{
          first,
          second,
          shared,
          total,
          breadth: breadth(first.op) + breadth(second.op),
          hasBlocker: canBlock(first.op) || canBlock(second.op),
          rolesKnown: [a.op, b.op].every((op) => op.position != null && op.blockCount != null)
        }];
      })).sort((a, b) => Number(b.hasBlocker) - Number(a.hasBlocker) || b.shared.length - a.shared.length || b.breadth - a.breadth || a.total - b.total || a.first.offer.shopSlot - b.first.offer.shopSlot);
      const pair = pairs[0];
      if (pair) choices.push({
        kind: "buy",
        priority: pair.hasBlocker || !pair.rolesKnown ? 57 : 53,
        cost: pair.first.offer.price,
        shopSlot: pair.first.offer.shopSlot,
        title: `\u5148\u4E70\u7B2C ${pair.first.offer.shopSlot + 1} \u683C\u7684${pair.first.op.name}`,
        note: `\u672C\u5E97\u8FD8\u53EF\u4E70\u7B2C ${pair.second.offer.shopSlot + 1} \u683C${pair.second.op.name}\uFF1B\u4E24\u5F20\u5171\u82B1 ${pair.total}\uFF0C\u4F59 ${e.money - pair.total}\u3002\u82E5\u4E24\u4EBA\u90FD\u80FD\u4E0A\u573A\uFF0C\u53EF\u6FC0\u6D3B${pair.shared.map((c) => `\u300C${c.name}\u300D`).join("\u3001")}\u3002${pair.hasBlocker ? `${pair.first.op.name}\u53EF\u5728\u8FD1\u6218\u4F4D\u963B\u6321\u3002` : ""}\u5B88\u7EBF\u6548\u679C\u5C1A\u672A\u4F30\u7B97\u3002`
      });
    }
    for (const offer of facts.visibleOffers) {
      if (!offer.affordable || offer.price < 0 || offer.price > e.money) continue;
      const op = operators.find((o) => o.name === offer.name);
      if (!op || op.obtain) continue;
      if (openingSecond && op.name === firstOpeningOp?.name) continue;
      const matches = (c) => c.shopSlot === offer.shopSlot && c.targetId === op.charId && c.price === offer.price;
      const held = units.filter((u) => u.operator === op.name);
      const ordinaryThird = facts.thirdCopies.some((c) => matches(c) && c.normalCopies === 2);
      if (ordinaryThird && copiesNeededForPromotion(op.name) === 2)
        return { missing: ["\u661F\u6781\u53EA\u9700\u4E24\u5F20\u5373\u53EF\u664B\u5347\uFF0C\u5F53\u524D\u5374\u8BFB\u5230\u4E24\u5F20\u666E\u901A\u661F\u6781\uFF1B\u8BF7\u91CD\u8BFB\u573A\u4E0A\u4E0E\u5907\u6218\u533A\u3002"], choices: [], readField: true };
      const third = ordinaryThird;
      const hasSecond = facts.secondCopies?.some((c) => matches(c) && c.normalCopies === 1);
      const promotion = third || hasSecond && copiesNeededForPromotion(op.name) === 2;
      if ((third || hasSecond) && (held.some((u) => u.elite == null) || held.filter((u) => u.elite === false).length !== (third ? 2 : 1))) {
        return { missing: ["\u5546\u5E97\u548C\u68CB\u76D8\u7684\u540C\u540D\u6301\u6709\u6570\u4E0D\u4E00\u81F4\uFF0C\u8BF7\u91CD\u8BFB\u672C\u56DE\u5408\u573A\u4E0A\u4E0E\u5907\u6218\u533A\u3002"], choices: [], readField: true };
      }
      if (facts.benchFull && !promotion) continue;
      const second = heldNames.has(op.name) && hasSecond;
      const nearBonds = !heldNames.has(op.name) ? covenants.filter((c) => !blockedBonds.has(c.id) && [...op.core, ...op.extra].includes(c.id) && c.thresholds.some((n) => n > 1 && n === 1 + operators.filter((o) => heldNames.has(o.name) && [...o.core, ...o.extra].includes(c.id)).length)) : [];
      const benchBonds = nearBonds.filter((c) => countsBenchForCovenant(c.id));
      const boardBonds = nearBonds.filter((c) => !countsBenchForCovenant(c.id));
      const reason = openingSecond && !canBlock(firstOpeningOp) && canBlock(op) ? "\u9996\u8F6E\u7B2C\u4E00\u5F20\u6682\u5B58\u5728\u5907\u6218\u533A\uFF0C\u7B2C\u4E8C\u5F20\u5148\u8865\u80FD\u5728\u8FD1\u6218\u4F4D\u963B\u6321\u7684\u5E72\u5458\uFF1B\u672C\u8F6E\u654C\u60C5\u5C1A\u672A\u4F30\u7B97\u3002" : promotion ? `${third ? "\u5DF2\u6709\u4E24\u5F20\u666E\u901A\u540C\u540D" : "\u661F\u6781\u5DF2\u6709\u4E00\u5F20\u666E\u901A\u540C\u540D\uFF0C\u4E24\u5F20\u5373\u53EF\u5408\u6210\u7CBE\u9510"}\uFF0C\u4E70\u5165\u53EF\u664B\u5347\u3002${e.level === 5 ? `\u664B\u5347\u540E\u53EF\u4ECE\u4E09\u540D\u514D\u8D39\u516D\u9636\u5E72\u5458\u4E2D\u9009\u4E00\u540D\uFF1B\u9886\u53D6\u524D\u522B\u5237\u65B0\u3002${e.upgradeCost != null && e.upgradeCost <= e.money ? `\u82E5\u5148\u5347\u516D\u672C\uFF0C\u82B1 ${e.upgradeCost}\u3001\u4F59 ${e.money - e.upgradeCost}\uFF1B\u8FD9\u91CC\u5148\u62FF\u786E\u5B9A\u7684\u664B\u5347\u5956\u52B1\uFF0C\u516D\u672C\u5237\u51FA\u76EE\u6807\u5361\u7684\u6982\u7387\u5C1A\u672A\u6838\u5B9E\u3002` : ""}` : ""}${strategyId === "band_bonus" ? "\u4E8C\u91CD\u594F\uFF1A\u82E5\u8FD9\u662F\u672C\u8F6E\u9996\u6B21\u664B\u5347\uFF0C\u8FD8\u53EF\u591A\u9886\u4E00\u6B21\u664B\u5347\u5956\u52B1\uFF1B\u9996\u6B21\u6B21\u6570\u672A\u8BFB\u5230\u3002" : ""}${promotionAcquireNote(op)}` : firstUnit ? canBlock(op) ? "\u573A\u4E0A\u548C\u5907\u6218\u533A\u5747\u4E3A\u7A7A\uFF0C\u5148\u4E70\u4E00\u540D\u80FD\u5728\u8FD1\u6218\u4F4D\u963B\u6321\u7684\u5E72\u5458\uFF1B\u672C\u8F6E\u654C\u60C5\u5C1A\u672A\u4F30\u7B97\u3002" : "\u573A\u4E0A\u548C\u5907\u6218\u533A\u5747\u4E3A\u7A7A\uFF0C\u5148\u8D2D\u5165\u9996\u540D\u53EF\u90E8\u7F72\u5E72\u5458\u3002" : nearBonds.length ? `${benchBonds.length ? `\u4E70\u5165\u6574\u5907\u533A\u5373\u53EF\u8865\u8DB3${benchBonds.map((c) => `\u300C${c.name}\u300D`).join("\u3001")}\u7684\u4EBA\u6570\u95E8\u69DB\u3002` : ""}${boardBonds.length ? `\u82E5\u80FD\u4E0E\u5DF2\u6301\u6709\u7684\u6210\u5458\u4E00\u540C\u90E8\u7F72\uFF0C\u53EF\u8865\u8DB3${boardBonds.map((c) => `\u300C${c.name}\u300D`).join("\u3001")}\u7684\u4EBA\u6570\u95E8\u69DB\u3002` : ""}` : second ? "\u573A\u4E0A\u6216\u5907\u6218\u533A\u5DF2\u6709\u4E00\u5F20\u666E\u901A\u540C\u540D\uFF0C\u4E70\u5165\u540E\u51D1\u6210\u4E24\u5F20\uFF0C\u8FD8\u5DEE\u4E00\u5F20\u664B\u5347\u3002" : "\u5F53\u524D\u6301\u6709\u60C5\u51B5\u6CA1\u6709\u663E\u793A\u76F4\u63A5\u664B\u5347\u6216\u5728\u573A\u540C\u540D\u6536\u76CA\u3002";
      const discountedKjerag = strategyId === "band_kjerag" && offer.price === 1 && [...op.core, ...op.extra].includes("kjerag");
      const priority = openingSecond && !canBlock(firstOpeningOp) && canBlock(op) ? 58 : promotion ? 60 : firstUnit ? canBlock(op) ? 56 : 55 : nearBonds.length && preservesInterest(offer.price) ? nearBonds.length >= 2 ? 50 : 45 : second && preservesInterest(offer.price) ? 35 : discountedKjerag ? 25 : 5;
      choices.push({
        kind: "buy",
        priority,
        cost: offer.price,
        shopSlot: offer.shopSlot,
        title: `\u4E70\u7B2C ${offer.shopSlot + 1} \u683C\u7684${op.name}`,
        note: `${reason}${discountedKjerag ? "\u96EA\u57DF\u793C\u8D60\uFF1A\u8FD9\u5F20\u8C22\u62C9\u683C\u5E72\u5458\u5F53\u524D\u6807\u4EF7 1\uFF0C\u6309\u8D27\u67B6\u4EF7\u683C\u8D2D\u4E70\u3002" : ""}\u82B1 ${offer.price}\uFF0C\u4F59 ${e.money - offer.price}\u3002`
      });
    }
    if (e.level < 6 && e.upgradeCost != null && e.upgradeCost >= 0 && e.upgradeCost <= e.money) {
      choices.push({
        kind: "upgrade",
        priority: preservesInterest(e.upgradeCost) ? 40 : 15,
        cost: e.upgradeCost,
        title: `\u70B9\u8C03\u5EA6\u4E2D\u5FC3\u5347\u7EA7\u5230 ${e.level + 1} \u7EA7`,
        note: `\u5347\u7EA7\u6269\u5927\u540E\u7EED\u5546\u5E97\u7684\u7B49\u9636\u8303\u56F4\u3002\u82B1 ${e.upgradeCost}\uFF0C\u4F59 ${e.money - e.upgradeCost}\u3002`
      });
    }
    if (facts.benchFull && confirmedNoPromotionPair(field, e.round)) {
      choices.push({
        kind: "hold",
        priority: 12,
        cost: 0,
        title: "\u6574\u5907\u533A\u5DF2\u6EE1\uFF0C\u5148\u5B89\u6392\u7A7A\u4F4D",
        note: "\u5F53\u524D\u6301\u6709\u540D\u5355\u6CA1\u6709\u4E24\u5F20\u666E\u901A\u540C\u540D\u5361\u53EF\u7B49\u7B2C\u4E09\u5F20\uFF1B\u5237\u65B0\u4E5F\u4E0D\u80FD\u76F4\u63A5\u4E70\u5165\u65B0\u7684\u666E\u901A\u5E72\u5458\u3002\u5148\u770B\u573A\u4E0A\u4E0E\u6574\u5907\u533A\uFF0C\u51B3\u5B9A\u6362\u4F4D\u6216\u51FA\u552E\uFF0C\u518D\u6309\u65B0\u5C40\u9762\u9009\u62E9\u3002"
      });
    }
    const refresh = facts.freeRefresh ? 0 : facts.refreshCost;
    if (refresh != null && refresh >= 0 && refresh <= e.money) {
      const effect = strategyRefresh(
        strategyId,
        facts,
        units.some((unit) => unit.zone === "board" && !unit.operator) ? null : new Set([...boardNames].filter((name) => name != null)),
        operators
      );
      choices.push({
        kind: "refresh",
        priority: refresh === 0 && !facts.benchFull ? 30 : 10,
        cost: refresh,
        title: refresh === 0 ? "\u70B9\u5546\u5E97\u7684\u514D\u8D39\u5237\u65B0" : "\u70B9\u5546\u5E97\u5237\u65B0",
        note: `\u6362\u6389\u5F53\u524D\u5546\u54C1\uFF0C\u82B1 ${refresh}\uFF0C${effect.note}\u4F59 ${e.money - refresh + effect.refund}\u3002${miracleTier === e.level ? `\u5947\u8FF9\u4E8C\u9636\u6BB5\u5DF2\u8FBE 100 \u5C42\uFF1A\u5237\u65B0\u540E\u6700\u53F3\u4FA7\u56FA\u5B9A\u4E3A ${miracleTier} \u9636\u5E72\u5458\uFF0C\u5177\u4F53\u662F\u8C01\u672A\u77E5\u3002` : ""}${refresh === 0 ? "\u514D\u8D39\u5237\u65B0\u6B21\u6570\u53EF\u7559\u5230\u540E\u7EED\u56DE\u5408\u3002" : ""}\u5176\u4F59\u65B0\u5546\u54C1\u672A\u77E5\u3002`
      });
    } else if (!facts.freeRefresh && refresh == null) {
      missing.push("\u5237\u65B0\u8D39\u7528\u672A\u8BFB\u5230\uFF0C\u672C\u6B21\u672A\u6BD4\u8F83\u4ED8\u8D39\u5237\u65B0\u3002");
    }
    if (e.rule === "carry") {
      choices.push({
        kind: "hold",
        priority: 20,
        cost: 0,
        title: "\u672C\u8F6E\u5148\u7559\u94B1",
        note: `\u5269\u4F59 ${e.money} \u8D44\u91D1\u5E26\u5230\u4E0B\u56DE\u5408\u3002${e.money >= 5 ? "\u4FDD\u4F4F\u5229\u6EDA\u5229\u7684\u989D\u5916 1 \u8D44\u91D1\u3002" : ""}`
      });
    } else {
      choices.push({
        kind: "hold",
        priority: 1,
        cost: 0,
        title: "\u672C\u8F6E\u5148\u4E0D\u4E70",
        note: `\u672C\u8F6E\u5269\u4F59 ${e.money} \u8D44\u91D1\u4F1A\u5728\u4F11\u6574\u7ED3\u675F\u65F6\u6E05\u96F6\uFF1B\u5F53\u524D\u6CA1\u6709\u66F4\u5408\u9002\u7684\u5DF2\u77E5\u64CD\u4F5C\u3002\u53EF\u7559\u4F4F\u51BB\u7ED3\u7684\u5546\u54C1\u3002`
      });
    }
    choices.sort((a, b) => b.priority - a.priority || a.cost - b.cost || (a.shopSlot ?? 0) - (b.shopSlot ?? 0));
    if (missing.length && choices[0]) choices[0].note += ` ${missing.join(" ")}`;
    const move = pressureMove(e.round, facts, placement);
    if (choices[0]?.kind === "hold" && move)
      choices.unshift({ kind: "move", priority: 21, cost: 0, ...move });
    return { missing, choices };
  }
  return __toCommonJS(openShopDecision_exports);
})();
