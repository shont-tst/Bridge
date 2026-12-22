import botLevels from "../botLevels.json";
import CheatSheetLink from "./CheatSheet";
import Info from "./Info";
import SuitText from "./SuitText";

// The ⓘ pop-ups that say how the app works things out. Odds from 100 sampled layouts carry a margin of error:
// at 50% a 95% range is about 10 points either way, narrower toward 0% or 100%. Close calls get more layouts.

const ODDS_MARGIN = (
  <p>
    <strong>Margin of error:</strong> 100 layouts is a sample, so a percentage can be off by up to about 10 points either
    way (less near 0% or 100%). When the top two cards are within 10 points, the app deals 100 more layouts to tell
    them apart.
  </p>
);

// Who plays the cards about like each level. Levels 7 to 9 come from published matches scored the same way as the
// bots (world championships, a top national league, regional events); levels 1 to 6 are estimates (docs/bots.md).
const PLAYS_LIKE = [
  "New to the game", "Beginner", "Beginner", "Improving", "Social player", "Club player",
  "Regional tournament", "National to world class", "Beyond the pros", "The bot's best",
];
const LEVELS = botLevels as Record<string, { declaring: number; defending: number }>;

export function BotStrengthInfo({ level }: { level?: number }) {
  return (
    <Info title="How bot strength works">
      <h4>Bidding</h4>
      <p>
        All bots bid by the <CheatSheetLink>No Fear Bridge cheat sheet</CheatSheetLink> and the table's conventions.
        Their bidding is <strong>intermediate</strong>, about the same at every level. What changes with the level is
        how much they weigh the score:
      </p>
      <ul>
        <li>
          <strong>Vulnerability</strong>, from level 6: vulnerable, they bid a close game, since it pays more. From
          level 8 they also take risks when only the other side is vulnerable: they compete on a little less and
          sacrifice over a game with a long fit and a weak hand.
        </li>
        <li>
          <strong>Part scores at rubber</strong>, from level 6: they stop as soon as a bid makes game. From level 8
          they also compete on lighter hands.
        </li>
        <li>Levels 1 to 5 bid the same whatever the score.</li>
      </ul>
      <h4>Card play</h4>
      <p>
        Strength sets how well the bots play the cards. The table shows the tricks a bot gives away per hand, against
        perfect play with all the cards face up, and who plays about like that.
      </p>
      <table className="levels">
        <thead>
          <tr><th>Level</th><th>Declaring</th><th>Defending</th><th>Plays like</th></tr>
        </thead>
        <tbody>
          {PLAYS_LIKE.map((who, i) => (
            <tr key={i} className={level === i + 1 ? "me" : undefined}>
              <td>{i + 1}</td>
              <td>{LEVELS[i + 1].declaring.toFixed(2)}</td>
              <td>{LEVELS[i + 1].defending.toFixed(2)}</td>
              <td>{who}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>
        Levels 7 to 9 are matched to published tournament play, the rest are estimates. The measure is kind to bots, and
        it can't see a clever misleading card. "Plays like" is about card play only.
      </p>
      <p>
        To pick a card, a bot deals out possible layouts of the cards it can't see, works out the best card in each with
        all the cards face up, and plays the card that does best across them.
      </p>
      <ul>
        <li>Higher levels try more layouts: 4 at level 1, rising to 48 at level 10.</li>
        <li>From level 3 up, the layouts fit what the bidding showed. Levels 1 and 2 ignore the bidding.</li>
        <li>Below level 10, a bot sometimes picks a good card that isn't quite the best, more often at lower levels.</li>
        <li>
          Levels 4 to 7 lose track of the side suits, as people do: which small cards have gone, and who showed out.
          They always remember trumps, tens and honors, and never miss a free ruff.
        </li>
        <li>Levels 1 to 9 now and then play a random card: 15% of the time at level 1, down to under 1% at level 9.</li>
      </ul>
    </Info>
  );
}

export function HintsInfo() {
  return (
    <Info title="How hints work">
      <p>
        <strong>Bidding:</strong> the hint is the call the system makes with your hand (the <CheatSheetLink /> and
        the table's conventions), with what it means.
      </p>
      <p>
        <strong>Card play:</strong> the app deals 100 layouts of the cards you can't see that fit the bidding and the play
        so far, works out each one with all the cards face up, and suggests the card that does best. It plays like the
        strongest bot, using only what you can see.
      </p>
      <p>
        The percentage is how often a card makes the contract (or beats it, when you defend) across those 100 layouts.
        Cards listed as "as good" did just as well. When the best cards make (or beat) the contract about equally
        often, the hint goes by one trick more, as the review does, and shows them on a second line ("But for an extra trick").
        When no card is likely to make (or beat) it, the hint goes by how often a card loses no trick, as the review
        does ("Loses no trick").
      </p>
      <p>
        <strong>Why:</strong> when a simple reason fits, the hint says it, such as an opponent who has shown out of a
        suit and would ruff it, trumps still to draw, a finesse that works when one opponent holds the honor, or on
        defense partner's suit or a trump lead to stop dummy's ruffs. It checks the reason on the same layouts, so it never peeks at
        hidden cards. <SuitText text={'A bidding hint may say why not a nearby call ("Not 2♦: that shows 6–10 HCP, and you have 11").'} />{" "}
        Most hints have no reason line.
      </p>
      {ODDS_MARGIN}
      <p>The review counts how many hints you used on each board.</p>
    </Info>
  );
}

export function ReviewInfo() {
  return (
    <Info title="How the review works">
      <p>
        <strong>Par</strong> is the result if both sides bid and played perfectly.
      </p>
      <p>
        <strong>With perfect play</strong> is how many tricks declarer could take if everyone played perfectly with all 52
        cards face up.
      </p>
      <p>
        <strong>A card that cost a trick</strong> is one after which its side could take fewer tricks, with all the cards
        face up, than it could before.
      </p>
      <p>
        Each of those cards is then judged on what its player could see at the time. The app deals 100 layouts of the
        hidden cards that fit the bidding and the play so far, and counts how often each card would still have taken the
        tricks the side could have had.
      </p>
      <ul>
        <li>
          <span className="tag mistake">Mistake</span> another card did at least 25 points better on those odds, so it was
          clearly the better bet. When the cards show a rule of thumb applied, such as second hand low, the review names
          it, and the rule has a short page in Learn &amp; practice.
        </li>
        <li>
          <span className="tag close">Close call</span> another card did 10 to 24 points better: a little better, but not
          counted as a mistake.
        </li>
        <li>
          <span className="tag close">Needs a guess</span> another card did at least 25 points better, but only if you
          also guessed right at your next decision in the hand. Not counted as a mistake.
        </li>
        <li>
          <span className="tag unlucky">Unlucky</span> the card played was as good a bet or better; the cards just lay badly
          this time.
        </li>
      </ul>
      <p>
        The review lists only Mistakes and calls that cost, since those are what you can work on, and yours start with
        what to do next time. A partner who is a person gets a line of their own. Tick “show …” under
        a list, or turn on Close calls in review under your name at the top right, to see the rest too.
      </p>
      <p>
        <strong>Margin of error:</strong> the percentages come from 100 layouts, so each can be off by up to about 10
        points either way (less near 0% or 100%). That's why a card has to be 10 points better before the review calls it
        anything but unlucky. When the card played is within 35 points of the best, the app deals 200 more layouts, which
        narrows the margin to about 6 points. The tricks with all cards face up are exact.
      </p>
      <p>
        <strong>Needs a guess</strong> is worked out after the board: on the layouts where the better card works, the app
        plays on with every other card seen until your side's next real choice, and counts only the card you could pick
        there without seeing the hidden hands.
      </p>
      <p>
        <strong>Bidding</strong> lists your side's calls that differ from the system's call with that hand. A sensible
        alternative is another call the system also allows.
      </p>
      <p>
        <strong>Helped or cost:</strong> a call off the system can work this time and still be a poor bet, so it's
        judged on 30 deals like this one: the app deals the other three hands to fit what the caller could see (their
        hand and the bidding so far). On each, it bids the auction out from that point twice, the system bidding every
        seat: once after the call made, once after the system's call. It scores both contracts, and the tag shows the
        average difference. When this deal went the other way, a note after the tag says so.
      </p>
      <p>
        <strong>Both scores assume perfect play</strong> (all cards face up), not what happened at the table. That way
        only the bidding is judged. A contract that made only because a defender slipped still counts as going down, and
        one that went down only from a misplay still counts as making. Card play is judged separately, under Cards that
        cost a trick.
      </p>
      <p>
        <strong>Played out:</strong> for a call that cost, the server later plays both contracts out on 30 deals like
        this one, with level 10 bots in all four seats, and says how often each made. It does this in its spare time,
        so the line can show up hours after the board.
      </p>
      <ul>
        <li>
          <span className="tag helped">Helped</span> your call scored more than 20 points better on average.
        </li>
        <li>
          <span className="tag mistake">Cost</span> the system's call scored more than 20 points better on average.
        </li>
      </ul>
      <p>
        30 deals bid by bots can't tell a small cost from none, so a call that cost less than 75 points on average is
        listed only when it also cost on this deal. The rest show when you tick “show …”.
      </p>
      <p>
        At rubber, a part score counts toward game. It's an estimate: after either call, the real players might have
        bid differently. When someone bid again after the call, their bid helped decide the result too.
      </p>
    </Info>
  );
}

/** The second table and how IMPs are worked out; `onClose` opens it from a tap on the IMPs themselves. */
export function SecondTableInfo({ onClose }: { onClose?: () => void }) {
  return (
    <Info title="How the second table works" onClose={onClose}>
      <p>
        After each board, the same deal is played again, as at a team match. Level 10 bots take your seat and your
        partner's, whoever your partner was, and the opponents are as they were: bots at your table's strength (a bot
        stands in for an opponent who was a person). Partners at the same table share one second table.
      </p>
      <p>
        <strong>IMPs (International Match Points)</strong> are how team matches score it. Both results are scored as at
        duplicate (at rubber, counting the part score already below the line), and the points between them become IMPs
        on the standard scale, from 0 to 24. Plus means you did better.
      </p>
      <p>
        <SuitText text="For example, the bot makes 4♥ for +420 and you go down for −200: 620 points apart, so −12 IMPs." /> A
        small difference counts for little, a missed game or slam for a lot.
      </p>
      <p>
        <strong>Bidding and play:</strong> the bidding's share scores both contracts as if every card were seen, so the
        card play doesn't count. The play is the rest, and includes how the bots played at the other table.
      </p>
      <p>
        <SuitText text="For example, you make 2♥ with an overtrick (+140) and the bot makes 4♥ (+420): −7 IMPs. With every card seen, hearts take 10 tricks, so your 2♥ is worth +170 against +420: bidding −6, which leaves play −1." />{" "}
        My stats splits the play into declaring (your side declared) and defense.
      </p>
      <p>
        Your side's result includes your partner's play, so one board says more about the cards and the partnership
        than about you, and the other bots don't always play the same way twice. So when the server has time to spare,
        it plays the deal 4 more times, and the review and My stats use the average of all 5.
        My stats averages it over your boards.
      </p>
    </Info>
  );
}

export function ParInfo() {
  return (
    <Info title="How par works">
      <p>
        <strong>Par</strong> is the score the board is worth if all four players bid and play perfectly, with every card
        seen. Each side bids as high as pays: the side with the cards plays its best contract, and the other side
        sacrifices when going down costs less.
      </p>
      <p>
        <strong>Score against par</strong> is your score minus par. Plus means you beat par, usually because the other
        side slipped.
      </p>
      <p>
        <SuitText text="For example, par is 4♥ for +420. You stop in 2♥ and make 10 tricks for +170: that's −250. If instead the opponents hold the cards for 4♥ (par −420) and they stop low, so you lose only 170, that's +250." />
      </p>
      <p>
        At rubber, each board is scored the way par is: game and part-score bonuses on the board, with any part score
        already below the line counting toward game.
      </p>
      <p>
        Par is a high bar, and one board says more about the cards than about you. My stats averages it over your boards,
        and the line shows the average day by day.
      </p>
    </Info>
  );
}

export function BiddingStatsInfo() {
  return (
    <Info title="How bidding is measured">
      <p>
        <strong>IMPs:</strong> the bidding's share of the second table. Your contract and the bot's are both scored as if
        every card were seen, so the card play doesn't count. Plus means your auctions reached better contracts.
      </p>
      <p>
        The bots on your side bid like every bot: at an intermediate level, by the <CheatSheetLink /> and the table's
        conventions. Bot strength changes only the card play. So this compares you with an intermediate bidder, not an
        expert.
      </p>
      <p>
        <strong>Calls off the system</strong> are calls the system wouldn't make with your hand. Sensible alternatives
        aren't counted. Leaving the system isn't always wrong: <strong>points per call</strong> compares the contract your
        call led to with the one the system's call would have, both with every card seen. It counts only calls nobody bid
        after, since otherwise later calls decided the contract.
      </p>
      <p>
        <strong>Limits:</strong> with every card seen, finesses and splits always go the right way, so a contract that
        needed luck counts as making. The other bots at the second table don't always bid the same way twice.
      </p>
    </Info>
  );
}

export function DeclaringStatsInfo() {
  return (
    <Info title="How declaring is measured">
      <p>
        <strong>IMPs:</strong> the play's share of the second table on boards your side declared. When a person
        partnering you declared, it's their play, since you were dummy.
      </p>
      <p>
        <strong>Level</strong> and <strong>tricks lost per hand</strong> count every card you chose as declarer (dummy's
        too), including when you played both hands for a bot partner, against perfect play with every card seen, as in the review, and compare them with the bots.
        <strong> Made</strong> counts only contracts that could make with every card seen.
      </p>
      <p>
        <strong>Limits:</strong> with every card seen, the right finesse is always known, so some tricks lost were the best
        bet at the time (the review marks them unlucky). The IMPs also depend on how the bots played at the other table.
      </p>
    </Info>
  );
}

export function DefenseStatsInfo() {
  return (
    <Info title="How defense is measured">
      <p>
        <strong>IMPs:</strong> the play's share of the second table on boards the other side declared. Your partner's
        defense and the declarer at the other table count too.
      </p>
      <p>
        <strong>Level</strong> and <strong>tricks given away per hand</strong> count your own cards against perfect play
        with every card seen, and compare them with the bots. <strong>Opening leads that cost a trick</strong> are leads
        that let declarer take one more trick with every card seen.
      </p>
      <p>
        <strong>Limits:</strong> a trick you give away costs only if declarer takes it, and a bot at your table's strength
        often doesn't. So the IMPs can be near zero while your level is below 10. A lead often costs only because of where
        the cards lie, which you couldn't see.
      </p>
    </Info>
  );
}

export function HelpUsedInfo() {
  return (
    <Info title="How Help used works">
      <p>
        The numbers are how often you used each kind of help, a board on average: <strong>hints</strong> you asked for
        (asking again on the same turn counts once), calls and cards you took back with <strong>Undo</strong>, and
        questions to your <strong>AI coach</strong> on your turn.
      </p>
      <p>
        Ticking one excludes every board where you used it, from every figure on the page, your level included. The
        boards stay in your hand history, and Show all brings them back.
      </p>
      <p>
        <strong>Why your stats may go up:</strong> people tend to ask for a hint, or take something back, on the hard
        boards. Excluding those leaves the easier ones, so your figures can look better with a tick, not worse. The bots
        your level is compared with play every board, hard ones included.
      </p>
    </Info>
  );
}

export function LevelInfo({ hands }: { hands: number }) {
  return (
    <Info title="How your level works">
      <p>
        Every card you choose is checked with all the cards face up, as in the review: a card that lets your side take
        fewer tricks than before loses tricks. Dummy's cards count to declarer.
      </p>
      <p>
        Your level compares the tricks you lose per hand, declaring and defending, with how each bot level does on the same
        deals: level 1 bots lose about 4 tricks a hand as declarer, level 10 bots under half a trick. It uses your last{" "}
        {hands} hands, up to 40.
      </p>
      <p>
        <strong>Margin of error:</strong> the range under your level is where it most likely sits (about 95% sure), worked
        out from how much the tricks you lose vary from hand to hand. It narrows as you play more hands. The top levels
        play very alike, so the range is wider there.
      </p>
    </Info>
  );
}

export function WhereItRunsInfo({ device }: { device: string }) {
  return (
    <Info title="Where bots and hints run">
      <p>
        The app picks the quickest place for the thinking. When the app opens, and at a table an hour or more after the
        last check, this {device} and the server time the same bot thinking, for a few seconds in the background. 2× means this {device} thinks twice as fast as the
        server: at 1× or more it plays the bots itself. In Chrome and Edge it checks again when a laptop goes on or
        off its charger. Check again runs it now.
      </p>
      <p>
        <strong>Faster or the same:</strong> your games with bots run on this {device}, with or without internet:
        on the boat or on a plane. At tables with other people the server plays the bots, since they hold cards you
        can't see, and this {device} works out your hints, your cards' odds and your second table.
      </p>
      <p>
        <strong>Slower:</strong> the server does it all while it has room. When it's nearly full, games with bots stay
        on this {device} so friends' tables still fit. A new {device} starts on the server until its first check.
      </p>
      <p>
        <strong>With no internet,</strong> this {device} plays the bots itself, and finished boards go to My stats once
        it's back online. If the internet drops in the middle of a hand on the server, this {device} takes over. A
        partner on the same Wi-Fi can still join: open Menu, then Invite to game, and they tap Join on Wi-Fi. Your phones
        then scan each other's codes.
      </p>
      <p>The app saves about 12 MB on this {device} so it can play without internet.</p>
    </Info>
  );
}
