using System.Text.Json;
using ASPAssistant.Core.Control;
using ASPAssistant.Core.Data;
using ASPAssistant.Core.Models;
using ASPAssistant.Core.Placement;

// Existing controlled m10 / SilverAsh core probe. No capture, input device or game connection.
string data = Path.GetFullPath(args.Single());
var adapter = await PlacementAdapter.LoadAsync(data);
var field = new FieldState("m10", 8, "replay", [new("board", 2, 1, 6, "银灰", "manual") { Status = "sure", Elite = true }], []);
var input = new PlacementInput(new("m10", field.UpdatedAt, [new("board", 2, 1, "银灰", "sure", true, [])]),
    8, "mode_single_20", true, null, ["SPECIAL", "ELEMENT", "DOT"], null, [], null, null,
    new Dictionary<string,string?>(), "balanced");
var plan = adapter.Compute(input) ?? throw new Exception("缺少推演结果");
var step = plan.Step ?? throw new Exception(plan.StepReason);
var move = PlacementActions.From(plan with { Moves = [step.Move] }, field).Single() as MoveAction;
if (move?.From != field.Units[0].Cell || move.To != step.Move.To || move.Expect != "银灰" ||
    move.Facing != step.Move.Facing || step.AfterLeaks >= step.BeforeLeaks)
    throw new Exception("单步结果、移动动作与当前棋盘不一致");
var board = new BoardRouteStore(data).View("m10", 8, true, null, input.Mode, null);
if (board?.Routes.Count is not > 0) throw new Exception("缺少第 8 回合敌路");
var ambiguous = adapter.Compute(input with { Round = 9, Mode = null });
if (ambiguous?.Step != null || ambiguous?.StepReason == null) throw new Exception("分叉敌路必须暂停");
var hp = new StrongholdAssistant.Host.RestHpHistory();
var at = DateTimeOffset.UnixEpoch;
hp.Observe(7, 12, at);
hp.Observe(7, 12, at);
if (hp.Confirmed(7)) throw new Exception("重复时间不能确认血量");
hp.Observe(7, 12, at.AddSeconds(1));
hp.Observe(8, 11, at.AddSeconds(2));
hp.Observe(8, null, at.AddSeconds(3));
hp.Observe(8, 8, at.AddSeconds(4));
if (hp.Confirmed(8)) throw new Exception("缺项或冲突读数不能确认血量");
hp.Observe(8, 8, at.AddSeconds(5));
var previousHp = hp.Previous ?? throw new Exception("未生成相邻回合血量");
if (previousHp.Round != 7 || previousHp.Before != 12 || previousHp.After != 8) throw new Exception("血量差错误");
hp.Observe(10, 6, at.AddSeconds(6));
hp.Observe(10, 6, at.AddSeconds(7));
if (hp.Previous != null) throw new Exception("禁止跨轮比较");
Console.WriteLine(JsonSerializer.Serialize(new { previousHp, field, plan, board, mode = input.Mode, input.EnemyTypes,
    ambiguousReason = ambiguous.StepReason }, new JsonSerializerOptions(JsonSerializerDefaults.Web)));
