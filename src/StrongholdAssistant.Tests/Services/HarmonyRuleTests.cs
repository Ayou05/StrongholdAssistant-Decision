using ASPAssistant.Core.Models;
using ASPAssistant.Core.Services;

namespace StrongholdAssistant.Tests.Services;

public sealed class HarmonyRuleTests
{
    private static readonly CovenantInfo[] Covenants =
    [
        new() { Name = "甲", BondType = "SEASON", ActivateCount = 3 },
        new() { Name = "乙", BondType = "SEASON", ActivateCount = 3 },
        new() { Name = "调和", BondType = "REGULAR", ActivateCount = 1 },
    ];

    private static readonly Operator[] Operators =
    [
        new() { Name = "甲一", CoreCovenants = ["甲"] },
        new() { Name = "甲二", CoreCovenants = ["甲"] },
        new() { Name = "调和一", AdditionalCovenants = ["调和"] },
        new() { Name = "调和二", AdditionalCovenants = ["调和"] },
    ];

    [Fact]
    public void HarmonyAddsOneToEveryCoreAndDoesNotStackTwice()
    {
        var calculator = new CovenantCalculator(Operators, Covenants, new Dictionary<string, string>());
        var lineup = new Lineup { Slots = [new() { OperatorName = "甲一" },
            new() { OperatorName = "调和一" }, new() { OperatorName = "调和二" }] };
        var result = calculator.Compute(lineup).ToDictionary(c => c.Name);

        Assert.Equal(2, result["甲"].Count);
        Assert.Equal(1, result["乙"].Count);
        Assert.Equal(2, result["调和"].Count);
        Assert.False(result["甲"].Activated);

        lineup.Slots[1].TransformedCovenant = "甲";
        Assert.Equal(3, calculator.Compute(lineup).Single(c => c.Name == "甲").Count);
        lineup.Slots[1].TransformedCovenant = "";

        lineup.Slots.Add(new() { OperatorName = "甲二" });
        Assert.True(calculator.Compute(lineup).Single(c => c.Name == "甲").Activated);
        lineup.Slots.Add(new() { OperatorName = "甲一" });
        Assert.Equal(3, calculator.Compute(lineup).Single(c => c.Name == "甲").Count);
    }

    [Fact]
    public void LineupSearchUsesOneHarmonyEffectEvenWithTwoHarmonyOperators()
    {
        var planner = new LineupPlanner(Operators, Covenants);
        var twoHarmony = planner.Plan(new PlannerRequest
        {
            Goals = [new("甲", 1, 3, false, true)],
            LockedOperators = new HashSet<string> { "调和一", "调和二" },
            PeopleOptions = [2], TransformOptions = [0],
        });
        Assert.Empty(twoHarmony.AllLineups);

        var completes = planner.Plan(new PlannerRequest
        {
            Goals = [new("甲", 1, 3, false, true)],
            LockedOperators = new HashSet<string> { "甲一", "甲二", "调和一" },
            PeopleOptions = [3], TransformOptions = [0],
        });
        Assert.Contains(completes.AllLineups, l => l.Counts["甲"] == 3 && l.HarmonyBonus["甲"] == 1);

        var noNative = planner.Plan(new PlannerRequest
        {
            Goals = [new("乙", 1, 1, false, true)],
            LockedOperators = new HashSet<string> { "调和一" },
            PeopleOptions = [1], TransformOptions = [0],
        });
        Assert.Contains(noNative.AllLineups, l => l.Counts["乙"] == 1);
    }
}
