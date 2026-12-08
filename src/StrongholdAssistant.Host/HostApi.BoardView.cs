using System.Text.Json;
using ASPAssistant.Core.Models;

namespace StrongholdAssistant.Host;

public sealed partial class HostApi
{
    private string _boardViewJson = "null";
    private sealed record BossBoardQuery(string BossId, string MapId, bool Solo, int Round);

    private BoardView? BossBoard(BossBoardQuery query) =>
        WithMapCells(_boardRouteStore.BossView(query.BossId, query.MapId, query.Solo, query.Round));

    public BoardView? Board()
    {
        var board = _boardRouteStore.View(Field?.MapId, Match.Economy?.Round,
            Match.Solo, Match.BossId, Match.Mode?.Id,
            Settings.Routes.Side == "auto" ? _boardPlayerSide : Settings.Routes.Side);
        return WithMapCells(board);
    }

    private BoardView? WithMapCells(BoardView? board) =>
        board is null ? null : board with { Cells = _placementAdapter.GetCells(board.MapId) };

    private void PublishBoardView()
    {
        var board = Board();
        string json = JsonSerializer.Serialize(board, JsonOptions);
        if (json == _boardViewJson) return;
        _boardViewJson = json;
        Changed?.Invoke("board", board!);
    }
}
