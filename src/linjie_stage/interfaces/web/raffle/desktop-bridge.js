// The exports are aliases in the upstream build. Keep this bridge and its pinned assets together.
import { C as useRaffle, u as useSocket } from "./assets/raffle-jnUKNz7v.js";

const socket = useSocket();
socket.disconnect();
useRaffle();

function upstreamStage(stage) {
    if (!stage || stage.phase === "cancelled") return null;
    return {
        id: stage.id,
        title: stage.title,
        keyword: stage.keyword,
        phase: stage.phase,
        prizes: stage.prizes,
        startAt: stage.start_at,
        openedAt: stage.opened_at,
        closesAt: stage.closes_at,
        entrantCount: stage.entrant_count,
        recent: stage.recent.slice(-5).reverse(),
        revealOrderIds: stage.reveal_order_ids,
        revealCursor: stage.reveal_cursor,
        showSummary: stage.show_summary,
        results: Object.fromEntries(Object.entries(stage.results).map(([id, winners]) => [
            id,
            winners.map(winner => ({
                uid: winner.participant_id,
                name: winner.name,
                avatar: winner.avatar,
                tag: winner.tag,
                redrawnAt: winner.redrawn_at,
            })),
        ])),
        revealedAt: stage.revealed_at,
        pool: stage.pool,
    };
}

window.setStageRaffle = (stage) => {
    const payload = { serverTime: Date.now(), stage: upstreamStage(stage) };
    for (const receive of socket.listeners("raffle_live")) receive(payload);
};
