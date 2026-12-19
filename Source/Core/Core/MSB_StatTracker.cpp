
#include "Core/MSB_StatTracker.h"

#include <algorithm>
#include <iomanip>
#include <fstream>
#include <ctime>

//For LocalPLayers
#include "Common/CommonPaths.h"
#include "Common/IniFile.h"
#include "Core/Core.h"
#include "Core/LocalPlayersConfig.h"
#include "Common/Version.h"

#include "Common/Random.h"
#include "Common/Swap.h"
#include "Common/Thread.h"

// Package for rendering info on screen
#include "VideoCommon/OnScreenDisplay.h"
#include <fmt/chrono.h>
#include <fmt/format.h>

#include <iostream>
#include "Config/MainSettings.h"

#include "Common/TagSet.h"

#include "Core/GeckoCodeConfig.h"
#include "Core/NetPlayClient.h"
#include "Core/NetPlayServer.h"

void StatTracker::Run(const Core::CPUThreadGuard& guard)
{
    lookForTriggerEvents(guard);
}

void StatTracker::lookForTriggerEvents(const Core::CPUThreadGuard& guard)
{
    // if (m_game_state != m_game_state_prev) {
    //     state_logger.writeToFile(c_game_state[m_game_state]);
    //     m_game_state_prev = m_game_state;
    // }

    if (m_event_state != m_event_state_prev) {
        // Write state on every change
        //state_logger.writeToFile(c_event_state[m_event_state]);
        if (m_game_info.currentEventVld()){
            // Add state of current event to event.history for logging purposes
            m_game_info.getCurrentEvent().history.push_back(m_event_state);

            if (m_event_state == EVENT_STATE::FINAL_RESULT && Config::Get(Config::MAIN_ENABLE_DEBUGGING)) {
            // Write state details on play over
                state_logger.writeToFile(fmt::format(
                    "Game State: {}\n"
                    "Event State: {}\n"
                    "Event Num: {}\n"
                    "Inning: {}\n"
                    "Half Inning: {}\n"
                    "Batter: {}\n"
                    "Pitcher: {}\n"
                    "Event History: \n{}\n",
                    c_game_state[m_game_state],
                    c_event_state[m_event_state],
                    m_game_info.getCurrentEvent().event_num,
                    m_game_info.getCurrentEvent().inning,
                    m_game_info.getCurrentEvent().half_inning,
                    (m_game_info.getCurrentEvent().runner_batter) ? cCharIdToCharName.at(m_game_info.getCurrentEvent().runner_batter->char_id) : "None",
                    (m_game_info.getCurrentEvent().pitch) ? cCharIdToCharName.at(m_game_info.getCurrentEvent().pitch->pitcher_char_id) : "Pitch Not Thrown Yet",
                    m_game_info.getCurrentEvent().stringifyHistory()
                ));
            
                            
                if (m_game_info.getCurrentEvent().result_of_atbat != static_cast<u8>(AT_BAT_RESULT::NONE)) {
                    u8 half_inning = m_game_info.getCurrentEvent().half_inning;

                    u8 batter_char_id = m_game_info.character_summaries[half_inning][m_game_info.getCurrentEvent().batter_roster_loc].char_id;
                    u8 pitcher_char_id = m_game_info.character_summaries[!half_inning][m_game_info.getCurrentEvent().pitcher_roster_loc].char_id;

                    std::string batter_name = cCharIdToCharName.at(batter_char_id);
                    std::string pitcher_name = cCharIdToCharName.at(pitcher_char_id);

                    if (Config::Get(Config::MAIN_ENABLE_DEBUGGING))
                    {
                      OSD::AddTypedMessage(
                          OSD::MessageType::GameStatePreviousPlayResult,
                          fmt::format("====PREVIOUS EVENT RESULT====\n"
                                      "Dead Ball Reason: {}\n"
                                      "Result of At Bat: {}\n"
                                      "RBI: {}\n"
                                      "Outs: {}\n"
                                      "Pitcher: {}\n"
                                      "Batter: {}\n",
                                      m_game_info.getCurrentEvent().dead_ball_reason,
                                      m_game_info.getCurrentEvent().result_of_atbat,
                                      m_game_info.getCurrentEvent().rbi,
                                      m_game_info.getCurrentEvent().outs, pitcher_name,
                                      batter_name),
                          10000, OSD::Color::RED);

                      OSD::AddTypedMessage(
                          OSD::MessageType::GameStatePreviousPlayInfo,
                          fmt::format(
                              "====PREVIOUS EVENT SUMMARY====\n"
                              "Event Num: {}\n"
                              "Inning: {}\n"
                              "Half Inning: {}\n"
                              "Batter: {}\n"
                              "Pitcher: {}\n"
                              "Event History: \n{}\n",
                              m_game_info.getCurrentEvent().event_num,
                              m_game_info.getCurrentEvent().inning,
                              m_game_info.getCurrentEvent().half_inning,
                              (m_game_info.getCurrentEvent().runner_batter) ?
                                  cCharIdToCharName.at(
                                      m_game_info.getCurrentEvent().runner_batter->char_id) :
                                  "None",
                              (m_game_info.getCurrentEvent().pitch) ?
                                  cCharIdToCharName.at(
                                      m_game_info.getCurrentEvent().pitch->pitcher_char_id) :
                                  "Pitch Not Thrown Yet",
                              m_game_info.getCurrentEvent().stringifyHistory()),
                          10000, OSD::Color::BLUE);
                    }
                };
            }
        }
        // Update previous event state variable for checking purposes
        m_event_state_prev = m_event_state;
    }

    if (m_game_state == GAME_STATE::INGAME) {
        if (m_game_info.currentEventVld()){
          if (Config::Get(Config::MAIN_ENABLE_DEBUGGING))
          {
            OSD::AddTypedMessage(
                OSD::MessageType::GameStateInfo,
                fmt::format(
                    "====CURRENT EVENT SUMMARY====\n"
                    "Game State: {}\n"
                    "Event State: {}\n"
                    "Event Num: {}\n"
                    "Inning: {}\n"
                    "Half Inning: {}\n"
                    "Batter: {}\n"
                    "Pitcher: {}\n"
                    "Event History: \n{}\n",
                    c_game_state[m_game_state], c_event_state[m_event_state],
                    m_game_info.getCurrentEvent().event_num, m_game_info.getCurrentEvent().inning,
                    m_game_info.getCurrentEvent().half_inning,
                    (m_game_info.getCurrentEvent().runner_batter) ?
                        cCharIdToCharName.at(m_game_info.getCurrentEvent().runner_batter->char_id) :
                        "None",
                    (m_game_info.getCurrentEvent().pitch) ?
                        cCharIdToCharName.at(m_game_info.getCurrentEvent().pitch->pitcher_char_id) :
                        "Pitch Not Thrown Yet",
                    m_game_info.getCurrentEvent().stringifyHistory()),
                3000, OSD::Color::CYAN);
          }
        }
    } else {
      if (Config::Get(Config::MAIN_ENABLE_DEBUGGING))
      {
        OSD::AddTypedMessage(OSD::MessageType::GameStateInfo, fmt::format(
            "Game State: {}\n"
            "Event State: {}\n",
            c_game_state[m_game_state],
            c_event_state[m_event_state]            
        ), 200, OSD::Color::CYAN);
        }
    }

    //Only matches that play the game start movie are recorded (as before: not practice,
    //minigames or the title screen demo). Remember it for as long as the game rel stays loaded
    const bool game_rel_loaded = static_cast<Core::RelNumber>(PowerPC::MMU::HostRead_U16(guard, aLoadedRel)) == Core::RelNumber::InGame;
    if (!game_rel_loaded)
        m_saw_game_start_movie = false;
    else if (static_cast<GAME_CONTROL_STATE>(PowerPC::MMU::HostRead_U8(guard, aGameControlStateCurr)) == GAME_CONTROL_STATE::GAME_START_MOVIE)
        m_saw_game_start_movie = true;

    //Start recording on the frame the game flags the match as started (the first at bat).
    //This runs before the At Bat State Machine so the first event is created on this same frame
    bool game_has_started = game_rel_loaded && m_saw_game_start_movie &&
                            (PowerPC::MMU::HostRead_U8(guard, aGameTypeSelected) != 4) &&
                            (PowerPC::MMU::HostRead_U8(guard, aGameHasStarted) != 0);
    if (m_game_state == GAME_STATE::PREGAME && game_has_started && !m_game_has_started_prev) {
        //Sample settings

        // Capture fast-reset-from-HUD at game start (the HUD gecko code is already applied
        // at boot, so this flag is authoritative by now), then immediately clear the global.
        // isLoadingFromHUD is a one-shot intent for the game being booted; clearing it here
        // prevents the value leaking into the next game played in the same session, which
        // previously left "Loaded from HUD": 1 on subsequent normal games.
        m_game_info.fastResetFromHUD = Gecko::isLoadingFromHUD;
        Gecko::setFastResetFromHUD(false);

        m_game_info.netplay = m_state.m_netplay_session;
        m_game_info.netplay_opponent_alias = m_state.m_netplay_opponent_alias;
        m_game_info.tag_set_id =
            m_state.m_netplay_session ? m_state.tag_set_id_netplay : m_state.tag_set_id_local;

        m_game_info.game_id = generateGameID();

        m_game_state = GAME_STATE::INGAME;

        std::string tag_set_id_str = "-1";
        if (m_game_info.tag_set_id.has_value()){
            tag_set_id_str = std::to_string(m_game_info.tag_set_id.value());
        }
        std::cout << "PREGAME->INGAME (GameID=" << gameIDToHex(m_game_info.game_id) << ", TagSetID=" << tag_set_id_str <<")\n";
        std::cout << "                (Netplay=" << m_game_info.netplay << ")\n";
    }
    m_game_has_started_prev = game_has_started;

    if (m_game_state == GAME_STATE::INGAME)
        applyPendingNetplayGameID();

    //At Bat State Machine
    if (m_game_state == GAME_STATE::INGAME){
        switch(m_event_state){
            case (EVENT_STATE::INIT_EVENT):
                //Create new event, collect runner data

                //Capture the rising edge of the AtBat Scene
        if (static_cast<GAME_CONTROL_STATE>(PowerPC::MMU::HostRead_U8(guard, aGameControlStateCurr)) == GAME_CONTROL_STATE::AT_BAT &&
            static_cast<GAME_CONTROL_STATE>(PowerPC::MMU::HostRead_U8(guard, aGameControlStatePrev)) != GAME_CONTROL_STATE::AT_BAT)
        {

                    m_game_info.events[m_game_info.event_num] = Event();
                    m_game_info.getCurrentEvent().event_num = m_game_info.event_num;

                    //Get users and captains
                    if (m_game_info.init_game == true) {
                        m_game_info.init_game = false;
                        initPlayerInfo(guard);
                    }

                    logEventState(guard, m_game_info.getCurrentEvent());
                    logGameInfo(guard);

                    m_game_info.getCurrentEvent().runner_batter = logRunnerInfo(guard, 0);
                    m_game_info.getCurrentEvent().runner_1 = logRunnerInfo(guard, 1);
                    m_game_info.getCurrentEvent().runner_2 = logRunnerInfo(guard, 2);
                    m_game_info.getCurrentEvent().runner_3 = logRunnerInfo(guard, 3);

                    // Initialize BOTH teams' fielder trackers up front (not just the fielding team).
                    // The batting/order/position struct is already populated in memory for both
                    // teams at game setup, so initTracker reads valid current positions for the
                    // batting team too. Without this, the batting team's fielder_map.current_pos
                    // retains stale data from the previous game (e.g. across a fast reset), which
                    // leaks the prior game's fielding layout into this game's first HUD write.
                    // The aBattingOrderAndPosition table is laid out by away/home (block 0 =
                    // away, block 1 = home), NOT by controller-port team0/team1. So the tracker
                    // index and the team_id passed to initTracker are the same away/home value.
                    // (Do not apply the team0/team1 port remap here that the pitcher/character
                    // stat tables require -- that swaps the two teams' fielder maps whenever the
                    // away player is on the team1 port.)
                    for (u8 away_home = 0; away_home < 2; ++away_home){
                        if (!m_fielder_tracker[away_home].initialized){
                            std::cout << " Initializing fielders for team: " << std::to_string(away_home) << "\n";
                            m_fielder_tracker[away_home].initTracker(guard, away_home);
                        }
                    }

                    m_event_state = EVENT_STATE::WAITING_FOR_EVENT;

                    std::cout << "Init event " << std::to_string(m_game_info.event_num) << "\n";
                }
                else if (hasLeftGame(guard)){
                    onGameQuit(guard);
                    m_event_state = EVENT_STATE::GAME_OVER;
                }
                break;
            //Look for Pitch
            case (EVENT_STATE::WAITING_FOR_EVENT): {
                //Handle quit to main menu
                if (hasLeftGame(guard)){
                    onGameQuit(guard);
                    m_event_state = EVENT_STATE::GAME_OVER;
                    break;
                }

                //Update OngoingGame
                if (!m_game_info.post_ongoing_game && m_game_info.update_ongoing_game){
                    updateOngoingGame(m_game_info.getCurrentEvent());
                    m_game_info.update_ongoing_game = false;
                }

                //Trigger Events to look for
                //1. Are runners stealing and pitcher stepped off the mound
                //2. Has pitch started?
                //3. Has game been paused, reinit 
                if (static_cast<GAME_CONTROL_STATE>(PowerPC::MMU::HostRead_U8(guard, aGameControlStateCurr)) == GAME_CONTROL_STATE::PAUSED){
                    std::cout << "Game paused, need to re-init event " << std::to_string(m_game_info.event_num) << "\n";
                    logGameInfo(guard);

                    // if there's a pause before the first pitch, do not run the update function since the initial post of the ongoing game hasn't happened yet.
                    if (m_game_info.post_ongoing_game == false)
                    {
                        updateOngoingGame(m_game_info.getCurrentEvent());
                    }
                    
                    m_event_state = EVENT_STATE::INIT_EVENT;
                }
                //Start the next event on a pitch or pickoff (writes HUD 'a')
                const auto special_live_ball_reason = static_cast<SPECIAL_LIVE_BALL_REASON>(PowerPC::MMU::HostRead_U8(guard, aAB_SpecialLiveBallReason));
                if (PowerPC::MMU::HostRead_U8(guard, aAB_PitchThrown) || special_live_ball_reason == SPECIAL_LIVE_BALL_REASON::PICKOFF){
                    //If HUD not produced for this event, produce HUD JSON
                    logGameInfo(guard);

                    if (m_game_info.getCurrentEvent().write_hud_ab.first) {
                        if (!NetPlay::NetPlay_IsDesyncDetected())
                        {
                            // decoded version
                            std::string hud_file_path = File::GetUserPath(D_HUDFILES_IDX) + "decoded.hud.json";
                            std::string json = getHUDJSON(std::to_string(m_game_info.event_num) + "a", m_game_info.getCurrentEvent(), m_game_info.previous_state, true);
                            File::Delete(hud_file_path);
                            File::WriteStringToFile(hud_file_path, json);

                            // encoded version
                            hud_file_path = File::GetUserPath(D_HUDFILES_IDX) + "hud.json";
                            json = getHUDJSON(std::to_string(m_game_info.event_num) + "a", m_game_info.getCurrentEvent(), m_game_info.previous_state, false);
                            File::Delete(hud_file_path);
                            File::WriteStringToFile(hud_file_path, json);
                        }

                        //No longer need to write HUD B
                        m_game_info.getCurrentEvent().write_hud_ab.first = false;
                    }

                    if(PowerPC::MMU::HostRead_U8(guard, aAB_PitchThrown)){
                        std::cout << "Pitch detected!\n";

                        //Check for fielder swaps
                        std::cout << " Evaluating fielders for team: " << std::to_string(!m_game_info.getCurrentEvent().half_inning) << "\n";
                        m_fielder_tracker[!m_game_info.getCurrentEvent().half_inning].evaluateFielders(guard);

                        m_game_info.getCurrentEvent().pitch = std::make_optional(Pitch());

                        //Check if pitcher was at center of mound, if so this is a potential DB
                        if (PowerPC::MMU::HostRead_U8(guard, aFielder_Pos_X) == 0){
                            m_game_info.getCurrentEvent().pitch->potential_db = true;
                            std::cout << "Potential DB!\n";
                        }

                        //Pitch has started
                        m_event_state = EVENT_STATE::PITCH_RESULT;
                    }
                    else if (special_live_ball_reason == SPECIAL_LIVE_BALL_REASON::PICKOFF){
                        std::cout << "Pick off attempt detected!\n";
                        m_event_state = EVENT_STATE::MONITOR_RUNNERS;
                        m_game_info.getCurrentEvent().pick_off_attempt = true;
                    }
                }
                break;
            }
            case (EVENT_STATE::PITCH_RESULT): //Look for contact or end of pitch

                // === Monitor ===
                //DBs
                //If the pitcher started in the center of the mound this is a potential DB
                //If the ball curves at any point it is no longer a DB
                if (m_game_info.getCurrentEvent().pitch->potential_db && (PowerPC::MMU::HostRead_U8(guard, aAB_PitcherHasCtrlofPitch) == 1)) {
                    if (floatConverter(PowerPC::MMU::HostRead_U32(guard, aAB_PitchCurveInput)) != 0) {
                        std::cout << "No longer potential DB!\n";
                        m_game_info.getCurrentEvent().pitch->potential_db = false;
                    }
                }
                //While pitch is in flight, record runner activity 
                //Log if runners are stealing
                if (m_game_info.getCurrentEvent().runner_1) {
                    logRunnerEvents(guard, & m_game_info.getCurrentEvent().runner_1.value());
                }
                if (m_game_info.getCurrentEvent().runner_2) {
                    logRunnerEvents(guard, & m_game_info.getCurrentEvent().runner_2.value());
                }
                if (m_game_info.getCurrentEvent().runner_3) {
                    logRunnerEvents(guard, &m_game_info.getCurrentEvent().runner_3.value());
                }

                // === Transition ===

                //Conditions to leave the state: Contact, Ball beyond batter, HBP
                //Contact
                if (PowerPC::MMU::HostRead_U8(guard, aAB_ContactMade)){
                    logPitch(guard, m_game_info.getCurrentEvent());
                    logContact(guard, m_game_info.getCurrentEvent());
                    m_event_state = EVENT_STATE::CONTACT_RESULT;
                }
                //If the ball gets behind the batter while mid pitch OR play flag is false (safety incase we miss the first cond), record miss
                else if (PowerPC::MMU::HostRead_U8(guard, aAB_MissedBall)){
                    logPitch(guard, m_game_info.getCurrentEvent());
                    m_event_state = EVENT_STATE::MONITOR_RUNNERS;
                }
                else if (PowerPC::MMU::HostRead_U8(guard, aAB_HitByPitch) == 1){
                    //Log HBP
                    logPitch(guard, m_game_info.getCurrentEvent());
                    if (!PowerPC::MMU::HostRead_U8(guard, aAB_PitchThrown)) {
                        m_game_info.getCurrentEvent().result_of_atbat = PowerPC::MMU::HostRead_U8(guard, aAB_FinalResult);
                        m_game_info.getCurrentEvent().dead_ball_reason = PowerPC::MMU::HostRead_U8(guard, aAB_DeadBallReason);
                        m_event_state = EVENT_STATE::PLAY_OVER;
                    }
                }

                break;
            case (EVENT_STATE::CONTACT_RESULT):                
                if (PowerPC::MMU::HostRead_U8(guard, aAB_ContactResult) != static_cast<u8>(BALL_RESULT_TYPE::IN_AIR)){
                    //Indicate that pitch resulted in contact and log contact details
                    m_game_info.getCurrentEvent().pitch->pitch_result = 6;
                    logContactResult(guard, &m_game_info.getCurrentEvent().pitch->contact.value()); //Land vs Caught vs Foul, Landing POS.
                    m_event_state = EVENT_STATE::MONITOR_RUNNERS;
                    break;
                }

                // === Monitor === 
                //Log ball pos.
                //Ball is still in air
                else{
                    Contact* contact = &m_game_info.getCurrentEvent().pitch->contact.value();
                    //Final Result Ball
                    contact->ball_x_pos.read_value(guard);
                    contact->ball_y_pos.read_value(guard);
                    contact->ball_z_pos.read_value(guard);
                }
                //Could bobble before the ball hits the ground.
                //Search for bobble if we haven't recorded one yet and the ball hasn't been collected yet
                if (!m_game_info.getCurrentEvent().pitch->contact->first_fielder.has_value() 
                 && !m_game_info.getCurrentEvent().pitch->contact->collect_fielder.has_value()){
                     
                    //Returns a fielder that has bobbled if any exist. Otherwise optional is nullptr
                    m_game_info.getCurrentEvent().pitch->contact->first_fielder = logFielderBobble(guard);
                }

                break;
            case (EVENT_STATE::MONITOR_RUNNERS):
                if (!PowerPC::MMU::HostRead_U8(guard, aAB_PitchThrown) &&
                    static_cast<SPECIAL_LIVE_BALL_REASON>(PowerPC::MMU::HostRead_U8(guard, aAB_SpecialLiveBallReason)) != SPECIAL_LIVE_BALL_REASON::PICKOFF){
                    m_game_info.getCurrentEvent().dead_ball_reason = PowerPC::MMU::HostRead_U8(guard, aAB_DeadBallReason);
                    m_game_info.getCurrentEvent().result_of_atbat = PowerPC::MMU::HostRead_U8(guard, aAB_FinalResult);
                    m_game_info.getCurrentEvent().final_ball_result = PowerPC::MMU::HostRead_U8(guard, aAB_ContactResult);
                    m_event_state = EVENT_STATE::PLAY_OVER;
                }
                else {
                    //Continue polling for fielder possession and bobbles until the ball is collected.
                    //Guard against pickoff events which reach MONITOR_RUNNERS without a pitch or contact.
                    if (m_game_info.getCurrentEvent().pitch.has_value() && m_game_info.getCurrentEvent().pitch->contact.has_value()){
                        if (!m_game_info.getCurrentEvent().pitch->contact->collect_fielder.has_value()){
                            if (!m_game_info.getCurrentEvent().pitch->contact->first_fielder.has_value())
                                m_game_info.getCurrentEvent().pitch->contact->first_fielder = logFielderBobble(guard);
                            m_game_info.getCurrentEvent().pitch->contact->collect_fielder = logFielderWithBall(guard);
                        }
                    }
                    logRunnerEvents(guard, &m_game_info.getCurrentEvent().runner_batter.value());
                    if (m_game_info.getCurrentEvent().runner_1) {
                        logRunnerEvents(guard, &m_game_info.getCurrentEvent().runner_1.value());
                    }
                    if (m_game_info.getCurrentEvent().runner_2) {
                        logRunnerEvents(guard, &m_game_info.getCurrentEvent().runner_2.value());
                    }
                    if (m_game_info.getCurrentEvent().runner_3) {
                        logRunnerEvents(guard, &m_game_info.getCurrentEvent().runner_3.value());
                    }
                }
                break;
            case (EVENT_STATE::PLAY_OVER):
                if (!PowerPC::MMU::HostRead_U8(guard, aAB_PitchThrown)){
                    m_game_info.getCurrentEvent().rbi = PowerPC::MMU::HostRead_U8(guard, aAB_RBI);

                    //runner_batter out, contact_secondary
                    logFinalResults(guard, m_game_info.getCurrentEvent());

                    //Determine if this was pitch was a DB
                    if (m_game_info.getCurrentEvent().pitch.has_value() && m_game_info.getCurrentEvent().pitch->potential_db){
                        m_game_info.getCurrentEvent().pitch->db = 1;
                        std::cout << "Logging DB!\n";
                    }

                    // Clear result of AB for pickoffs
                    if (m_game_info.getCurrentEvent().pick_off_attempt) {
                        m_game_info.getCurrentEvent().result_of_atbat = static_cast<u8>(AT_BAT_RESULT::NONE);
                    }

                    m_event_state = EVENT_STATE::FINAL_RESULT;
                    std::cout << "Play over\n";
                }
                break;
            case (EVENT_STATE::FINAL_RESULT): {
                // A replay loads the state saved at the pitch's windup, so the stats, score and
                // end-of-game flag read as they were before the play, and replaying a game-ending
                // play sets the end-of-game flag again. Wait for the game to put the real state
                // back after the replay before writing the HUD or ending the game.
                if (PowerPC::MMU::HostRead_U8(guard, aAB_ReplayInd) != 0){
                    if (hasLeftGame(guard)){
                        // The play is finished, so keep its event: onGameQuit drops the current one
                        ++m_game_info.event_num;
                        onGameQuit(guard);
                        m_event_state = EVENT_STATE::GAME_OVER;
                    }
                    break;
                }

                //Log post event HUD to file
                if (m_game_info.getCurrentEvent().write_hud_ab.second){

                    //Fill in current state for HUD
                    logGameInfo(guard);

                    if (m_game_info.post_ongoing_game == true) {
                        m_game_info.post_ongoing_game = false;
                        postOngoingGame(m_game_info.getCurrentEvent());
                    }

                    //Store current state as previous state
                    m_game_info.previous_state = m_game_info.getCurrentEvent();

                    if (!NetPlay::NetPlay_IsDesyncDetected())
                    {
                        // decoded version
                        std::string hud_file_path = File::GetUserPath(D_HUDFILES_IDX) + "decoded.hud.json";
                        std::string json = getHUDJSON(std::to_string(m_game_info.event_num) + "b", m_game_info.getCurrentEvent(), m_game_info.previous_state, true);
                        File::Delete(hud_file_path);
                        File::WriteStringToFile(hud_file_path, json);

                        // encoded version
                        hud_file_path = File::GetUserPath(D_HUDFILES_IDX) + "hud.json";
                        json = getHUDJSON(std::to_string(m_game_info.event_num) + "b", m_game_info.getCurrentEvent(), m_game_info.previous_state, false);
                        File::Delete(hud_file_path);
                        File::WriteStringToFile(hud_file_path, json);
                    }

                    //No longer need to write HUD B
                    m_game_info.getCurrentEvent().write_hud_ab.second = false;
                }

                // === Transitions ===

                const auto game_control_state = static_cast<GAME_CONTROL_STATE>(PowerPC::MMU::HostRead_U8(guard, aGameControlStateCurr));
                if (game_control_state == GAME_CONTROL_STATE::TRANSITION_PREPARE_NEXT_PLAY){
                    //Increment event count
                    ++m_game_info.event_num;
                    //Save position as prev position
                    u8 fielding_team_id = (m_game_info.previous_state.value().half_inning == 1) ? 0 : 1;
                    m_fielder_tracker[fielding_team_id].incrementBattersForPosition();
                    m_fielder_tracker[fielding_team_id].newBatter();
                    m_event_state = EVENT_STATE::INIT_EVENT;
                    m_game_info.update_ongoing_game = true;
                    std::cout << "Logging Final Result\n" << "Starting next AB\n\n";
                }
                else if (game_control_state == GAME_CONTROL_STATE::AT_BAT && !m_game_info.previous_state.value().pitch.has_value()){
                    //Increment event count
                    ++m_game_info.event_num;
                    m_event_state = EVENT_STATE::INIT_EVENT;
                    std::cout << "Logging Final Result\n" << "Pickoff over\n\n";
                }
                else if ((game_control_state == GAME_CONTROL_STATE::MVP_END_GAME_SCREEN) || (PowerPC::MMU::HostRead_U8(guard, aEndOfGameFlag) == 1)){
                    //Increment event count
                    m_event_state = EVENT_STATE::GAME_OVER;
                    std::cout << "Logging Final Result\n" << "Game Over\n\n";
                }
                //The at-bat goes on even if a runner made the third out (caught stealing), as the same batter leads off next inning
                else if (m_game_info.getCurrentEvent().result_of_atbat == static_cast<u8>(AT_BAT_RESULT::NONE)) {
                    ++m_game_info.event_num;
                    m_event_state = EVENT_STATE::INIT_EVENT;
                    std::cout << "Logging Final Result\n" << "Starting next pitch of AB\n\n";
                }
                break;
            }
            case (EVENT_STATE::GAME_OVER):
                std::cout << "Game Over. Waiting for next game\n";
                break;
            case (EVENT_STATE::UNDEFINED):
                std::cout << "UNDEFINED STATE\n";
                m_event_state = EVENT_STATE::INIT_EVENT;
                break;                
            default:
                std::cout << "Unknown Event State\n";
                m_event_state = EVENT_STATE::INIT_EVENT;
                break;
        }
    }

    //Game State Machine
    switch (m_game_state){ // crashed here in debugging "Access violation reading location 0xFFFFFFFFFFFFFFFF"
        case (GAME_STATE::PREGAME):
            //Handled above the At Bat State Machine
            break;
        case (GAME_STATE::INGAME):
            if (m_event_state == EVENT_STATE::GAME_OVER){
                logGameInfo(guard);
                std::cout << "Logging Character Stats\n";

                std::string jsonPath = getStatJsonPath("decoded.");
                std::string json = getStatJSON(true);
                    
                File::WriteStringToFile(jsonPath, json);

                jsonPath = getStatJsonPath("");
                json = getStatJSON(false, true);
                //TODO: See if user has signed up for beta test features in future
                File::WriteStringToFile(jsonPath, json);

                OSD::AddTypedMessage(OSD::MessageType::GameStateInfo, "Submitting game to server",
                                     500, OSD::Color::RED);

                json = getStatJSON(false, false);
                if (shouldSubmitGame())
                {
                    m_http.Post("https://api.projectrio.app/populate_db/", json,
                                {{"Content-Type", "application/json"}});
                    OSD::AddTypedMessage(OSD::MessageType::GameStateInfo, "Done submitting game",
                                         5000, OSD::Color::GREEN);
                }

                std::cout << "Logging to " << jsonPath << "\n";
                std::cout << "INGAME->ENDGAME\n";


                m_game_state = GAME_STATE::ENDGAME_LOGGED;
            }
            break;
        case (GAME_STATE::ENDGAME_LOGGED):
            init();

            std::cout << "ENDGAME->PREGAME\n";
            break;
        case (GAME_STATE::UNDEFINED):
            std::cout << "UNDEFINED GAME STATE\n";
            m_event_state = EVENT_STATE::INIT_EVENT;
            break;
        default:
            std::cout << "Unknown Game State\n";
            m_event_state = EVENT_STATE::INIT_EVENT;
            break;        
    }
}

void StatTracker::logGameInfo(const Core::CPUThreadGuard& guard){

    std::time_t unix_time = std::time(nullptr);

    m_game_info.end_unix_date_time = std::to_string(unix_time);
    m_game_info.end_local_date_time = std::asctime(std::localtime(&unix_time));
    m_game_info.end_local_date_time.pop_back();

    m_game_info.stadium = PowerPC::MMU::HostRead_U8(guard, aStadiumId);

    m_game_info.innings_selected = PowerPC::MMU::HostRead_U8(guard, aInningsSelected);
    m_game_info.innings_played = PowerPC::MMU::HostRead_U8(guard, aAB_Inning);

    ////Captains
    //if (m_game_info.away_port == m_game_info.team0_port){
    //    m_game_info.away_captain = PowerPC::MMU::HostRead_U8(aTeam0_Captain);
    //    m_game_info.home_captain = PowerPC::MMU::HostRead_U8(aTeam1_Captain);
    //}
    //else{
    //    m_game_info.away_captain = PowerPC::MMU::HostRead_U8(aTeam1_Captain);
    //    m_game_info.home_captain = PowerPC::MMU::HostRead_U8(aTeam0_Captain);
    //}

    m_game_info.away_score = PowerPC::MMU::HostRead_U16(guard, aAwayTeam_Score);
    m_game_info.home_score = PowerPC::MMU::HostRead_U16(guard, aHomeTeam_Score);

    for (int team=0; team < cNumOfTeams; ++team){
        for (int roster=0; roster < cRosterSize; ++roster){
            logDefensiveStats(guard, team, roster);
            logOffensiveStats(guard, team, roster);
        }
    }
}

void StatTracker::logDefensiveStats(const Core::CPUThreadGuard& guard, int in_team_id, int roster_id)
{
    u32 offset = (in_team_id * cRosterSize * c_defensive_stat_offset) + (roster_id * c_defensive_stat_offset);

    u32 ingame_attribute_table_offset = (in_team_id * cRosterSize * c_roster_table_offset) + (roster_id * c_roster_table_offset);
    u32 is_starred_offset = (in_team_id * cRosterSize) + roster_id;

    u8 team_id_port = (in_team_id == 0) ? m_game_info.team0_port : m_game_info.team1_port;
    u8 idx = (team_id_port == m_game_info.home_port);
    
    auto& stat = m_game_info.character_summaries[idx][roster_id].end_game_defensive_stats;

    m_game_info.character_summaries[idx][roster_id].is_starred = PowerPC::MMU::HostRead_U8(guard, aPitcher_IsStarred + is_starred_offset);

    stat.batters_faced       = PowerPC::MMU::HostRead_U8(guard, aPitcher_BattersFaced + offset);
    stat.runs_allowed        = PowerPC::MMU::HostRead_U16(guard, aPitcher_RunsAllowed + offset);
    stat.earned_runs         = PowerPC::MMU::HostRead_U16(guard, aPitcher_EarnedRuns + offset);
    stat.batters_walked      = PowerPC::MMU::HostRead_U16(guard, aPitcher_BattersWalked + offset);
    stat.batters_hit         = PowerPC::MMU::HostRead_U16(guard, aPitcher_BattersHit + offset);
    stat.hits_allowed        = PowerPC::MMU::HostRead_U16(guard, aPitcher_HitsAllowed + offset);
    stat.homeruns_allowed    = PowerPC::MMU::HostRead_U16(guard, aPitcher_HRsAllowed + offset);
    stat.pitches_thrown      = PowerPC::MMU::HostRead_U16(guard, aPitcher_PitchesThrown + offset);
    stat.stamina             = PowerPC::MMU::HostRead_U16(guard, aPitcher_Stamina + offset);
    stat.was_pitcher         = PowerPC::MMU::HostRead_U8(guard, aPitcher_WasPitcher + offset);
    stat.batter_outs         = PowerPC::MMU::HostRead_U8(guard, aPitcher_BatterOuts + offset);
    stat.outs_pitched        = PowerPC::MMU::HostRead_U8(guard, aPitcher_OutsPitched + offset);
    stat.strike_outs         = PowerPC::MMU::HostRead_U8(guard, aPitcher_StrikeOuts + offset);
    stat.star_pitches_thrown = PowerPC::MMU::HostRead_U8(guard, aPitcher_StarPitchesThrown + offset);

    //Get inherent values. Doesn't strictly belong here but we need the adjusted_team_id
    m_game_info.character_summaries[idx][roster_id].char_id = PowerPC::MMU::HostRead_U8(guard, aInGame_CharAttributes_CharId + ingame_attribute_table_offset);
    m_game_info.character_summaries[idx][roster_id].fielding_hand = PowerPC::MMU::HostRead_U8(guard, aInGame_CharAttributes_FieldingHand + ingame_attribute_table_offset);
    m_game_info.character_summaries[idx][roster_id].batting_hand = PowerPC::MMU::HostRead_U8(guard, aInGame_CharAttributes_BattingHand + ingame_attribute_table_offset);

}

void StatTracker::logOffensiveStats(const Core::CPUThreadGuard& guard, int in_team_id, int roster_id){
    u32 offset = ((in_team_id * cRosterSize * c_offensive_stat_offset)) + (roster_id * c_offensive_stat_offset);

    u8 team_id_port = (in_team_id == 0) ? m_game_info.team0_port : m_game_info.team1_port;
    u8 idx = (team_id_port == m_game_info.home_port);

    auto& stat = m_game_info.character_summaries[idx][roster_id].end_game_offensive_stats;

    stat.at_bats          = PowerPC::MMU::HostRead_U8(guard, aBatter_AtBats + offset);
    stat.hits             = PowerPC::MMU::HostRead_U8(guard, aBatter_Hits + offset);
    stat.singles          = PowerPC::MMU::HostRead_U8(guard, aBatter_Singles + offset);
    stat.doubles          = PowerPC::MMU::HostRead_U8(guard, aBatter_Doubles + offset);
    stat.triples          = PowerPC::MMU::HostRead_U8(guard, aBatter_Triples + offset);
    stat.homeruns         = PowerPC::MMU::HostRead_U8(guard, aBatter_Homeruns + offset);
    stat.successful_bunts = PowerPC::MMU::HostRead_U8(guard, aBatter_BuntSuccess + offset);
    stat.sac_flys         = PowerPC::MMU::HostRead_U8(guard, aBatter_SacFlys + offset);
    stat.strikouts        = PowerPC::MMU::HostRead_U8(guard, aBatter_Strikeouts + offset);
    stat.walks_4balls     = PowerPC::MMU::HostRead_U8(guard, aBatter_Walks_4Balls + offset);
    stat.walks_hit        = PowerPC::MMU::HostRead_U8(guard, aBatter_Walks_Hit + offset);
    stat.rbi              = PowerPC::MMU::HostRead_U8(guard, aBatter_RBI + offset);
    stat.bases_stolen     = PowerPC::MMU::HostRead_U8(guard, aBatter_BasesStolen + offset);
    stat.star_hits        = PowerPC::MMU::HostRead_U8(guard, aBatter_StarHits + offset);

    m_game_info.character_summaries[idx][roster_id].end_game_defensive_stats.big_plays = PowerPC::MMU::HostRead_U8(guard, aBatter_BigPlays + offset);
}

void StatTracker::logEventState(const Core::CPUThreadGuard& guard, Event& in_event){
    in_event.inning          = PowerPC::MMU::HostRead_U8(guard, aAB_Inning);
    in_event.half_inning     = PowerPC::MMU::HostRead_U8(guard, aAB_HalfInning);

    //Figure out scores
    in_event.away_score = PowerPC::MMU::HostRead_U16(guard, aAwayTeam_Score);
    in_event.home_score = PowerPC::MMU::HostRead_U16(guard, aHomeTeam_Score);

    // Team hits
    in_event.away_hits = PowerPC::MMU::HostRead_U16(guard, aAwayTeam_Hits);
    in_event.home_hits = PowerPC::MMU::HostRead_U16(guard, aHomeTeam_Hits);

    in_event.balls           = PowerPC::MMU::HostRead_U8(guard, aAB_Balls);
    in_event.strikes         = PowerPC::MMU::HostRead_U8(guard, aAB_Strikes);
    in_event.outs            = PowerPC::MMU::HostRead_U8(guard, aAB_Outs);
    
    //Figure out star ownership
    if (m_game_info.team0_port == m_game_info.away_port){
        in_event.away_stars = PowerPC::MMU::HostRead_U8(guard, aAB_P1_Stars);
        in_event.home_stars = PowerPC::MMU::HostRead_U8(guard, aAB_P2_Stars);
    }
    else {
        in_event.away_stars = PowerPC::MMU::HostRead_U8(guard, aAB_P2_Stars);
        in_event.home_stars = PowerPC::MMU::HostRead_U8(guard, aAB_P1_Stars);
    }
    
    in_event.is_star_chance  = PowerPC::MMU::HostRead_U8(guard, aAB_IsStarChance);
    in_event.chem_links_ob   = PowerPC::MMU::HostRead_U8(guard, aAB_ChemLinksOnBase);

    //The following stamina lookup requires team_id to be in teams of team0 or team1

    auto batter_fielder_ports = getBatterFielderPorts(guard);
    u8 pitching_team = (batter_fielder_ports.second == m_game_info.team1_port); //1 if the pitching team is team1
    u8 pitcher_roster_loc = PowerPC::MMU::HostRead_U8(guard, aAB_PitcherRosterID);
    
    //Calc the pitcher stamina offset and add it to the base stamina addr - TODO move to EventSummary
    u32 pitcherStaminaOffset = ((pitching_team * cRosterSize * c_defensive_stat_offset) + (pitcher_roster_loc * c_defensive_stat_offset));
    in_event.pitcher_stamina = PowerPC::MMU::HostRead_U16(guard, aPitcher_Stamina + pitcherStaminaOffset);

    in_event.pitcher_roster_loc = PowerPC::MMU::HostRead_U8(guard, aAB_PitcherRosterID);
    in_event.batter_roster_loc  = PowerPC::MMU::HostRead_U8(guard, aAB_BatterRosterID);
    in_event.catcher_roster_loc = PowerPC::MMU::HostRead_U8(guard, aFielder_RosterLoc + (1 * cFielder_Offset));

    // Track both teams' current batter positions so the fielding team's is preserved across half-innings
    in_event.away_batter_roster_loc = static_cast<u8>(PowerPC::MMU::HostRead_U32(guard, aAB_AwayBatter)) - 1;
    in_event.home_batter_roster_loc = static_cast<u8>(PowerPC::MMU::HostRead_U32(guard, aAB_HomeBatter)) - 1;

    // Read per-inning scores for each team up to the current inning
    // Memory layout: current score (u16) followed by 18 inning scores (u16 each)
    for (u8 i = 0; i < in_event.inning && i < 18; ++i) {
        in_event.away_inning_scores[i] = PowerPC::MMU::HostRead_U16(guard, aAwayTeam_Score + ((i + 1) * 2));
        in_event.home_inning_scores[i] = PowerPC::MMU::HostRead_U16(guard, aHomeTeam_Score + ((i + 1) * 2));
    }
}

void StatTracker::logContact(const Core::CPUThreadGuard& guard, Event& in_event){
    std::cout << "Logging Contact\n";

    Pitch* pitch = &in_event.pitch.value();
    //Create contact object to populate and get a ptr to it
    pitch->contact = std::make_optional(Contact());
    std::cout << "  Pitch Type: " << std::to_string(in_event.pitch->pitch_type) << "\n";
    Contact* contact = &in_event.pitch->contact.value();

    contact->power.read_value(guard);
    contact->vert_angle.read_value(guard);
    contact->horiz_angle.read_value(guard);
    contact->ball_x_velo.read_value(guard);
    contact->ball_y_velo.read_value(guard);
    contact->ball_z_velo.read_value(guard);
    contact->ball_contact_x_pos.read_value(guard);
    contact->ball_contact_z_pos.read_value(guard);
    contact->contact_absolute.read_value(guard);
    contact->contact_quality.read_value(guard);
    contact->rng1.read_value(guard);
    contact->rng2.read_value(guard);
    contact->rng3.read_value(guard);
    contact->type_of_contact.read_value(guard);
    contact->moon_shot.read_value(guard);
    contact->charge_power_up.read_value(guard);
    contact->charge_power_down.read_value(guard);
    contact->input_direction_push_pull.read_value(guard);
    contact->frame_of_swing.read_value(guard);

    //The game clears aAB_MoonShot on non-perfect contact, so detect the attempt from its trigger conditions.
    //Uses the stars from the start of the event since the swing has already spent them.
    u8 batter_stars = (in_event.half_inning == 0) ? in_event.away_stars : in_event.home_stars;
    if (contact->moon_shot.get_value() == static_cast<u8>(MOON_SHOT_STATUS::NONE) && PowerPC::MMU::HostRead_U8(guard, aAB_StarSwing) != 0
        && PowerPC::MMU::HostRead_U8(guard, aAB_FullyCharged) != 0 && batter_stars >= cMoonShot_StarCost) {
        contact->moon_shot.set_value(static_cast<u8>(MOON_SHOT_STATUS::FAILED_ATTEMPT));
    }

    //More ball flight info
    contact->ball_max_height.read_value(guard);
    contact->ball_hang_time.read_value(guard);

    u32 aStickInput = aAB_ControlStickInput + (getBatterFielderPorts(guard).first * cControl_Offset);
    //std::cout << "Batter Port=" << std::to_string(getBatterFielderPorts().first) << " Stick Addr=" << std::hex << aStickInput << " Stick Value=" << (PowerPC::MMU::HostRead_U16(guard, aStickInput) & 0xF) << "\n";
    contact->input_direction_stick.set_value(PowerPC::MMU::HostRead_U16(guard, aStickInput) & 0xF); //Mask off the lower 4 bits which are the control stick directions
    //std::cout << "  Stick Value Decoded=" << decode("StickVec", contact->input_direction_stick.get_value(), true) << "\n";
    std::cout << "SWING: " << contact->frame_of_swing.get_key_value_string().first << "=" << contact->frame_of_swing.get_key_value_string().second << "\n";
    std::cout << "\n";
}

void StatTracker::logPitch(const Core::CPUThreadGuard& guard, Event& in_event){
    std::cout << "Logging Pitching\n";

    in_event.pitch->logged = true;
    in_event.pitch->pitcher_team_id    = !in_event.half_inning;
    in_event.pitch->pitcher_char_id    = PowerPC::MMU::HostRead_U8(guard, aAB_PitcherID);
    in_event.pitch->pitch_type         = PowerPC::MMU::HostRead_U8(guard, aAB_PitchType);
    in_event.pitch->charge_type        = PowerPC::MMU::HostRead_U8(guard, aAB_ChargePitchType);
    in_event.pitch->star_pitch         = ((PowerPC::MMU::HostRead_U8(guard, aAB_StarPitch_NonCaptain) > 0) || (PowerPC::MMU::HostRead_U8(guard, aAB_StarPitch_Captain) > 0));
    in_event.pitch->pitch_speed        = PowerPC::MMU::HostRead_U8(guard, aAB_PitchSpeed);

    in_event.pitch->ball_z_strike_vs_ball = PowerPC::MMU::HostRead_U32(guard, aAB_PitchBallPosZStrikezone);
    in_event.pitch->bat_contact_x_pos.read_value(guard);
    in_event.pitch->bat_contact_z_pos.read_value(guard);

    float ballposz_strikezone = floatConverter(in_event.pitch->ball_z_strike_vs_ball);
    float strikezone_left = floatConverter(PowerPC::MMU::HostRead_U32(guard, aAB_PitchStrikezoneEdgeLeft));
    float strikezone_right = floatConverter(PowerPC::MMU::HostRead_U32(guard, aAB_PitchStrikezoneEdgeRight));
    in_event.pitch->ball_in_strikezone = (strikezone_left < ballposz_strikezone && ballposz_strikezone < strikezone_right) ? 1 : 0;
    
    // === Batter info ===

    //First slap,charge,star,bunt
    u8 swing_type = PowerPC::MMU::HostRead_U8(guard, aAB_TypeOfSwing);  // 0=Slap, 1=charge, 3=bunt
    u8 miss_type = PowerPC::MMU::HostRead_U8(guard, aAB_Miss_SwingOrBunt); // 0=NoSwing, 1=Swing, 2=Bunt
    u8 star_swing = PowerPC::MMU::HostRead_U8(guard, aAB_StarSwing);
    u8 adjusted_swing = 0; //0=miss, 1=slap, 2=charge, 3=star, 4=bunt
    //Adjust swing to definition
    if (star_swing != 0 && hasEnoughStarsForStarSwing(guard, in_event)){
        adjusted_swing = 3;
    }
    else if (miss_type == 2) { // non-contact bunts don't set swing type, causing the need for this extra check
        adjusted_swing = 4;
    }
    else {
        adjusted_swing = swing_type + 1;
    }

    //Use adjusted swing if the batter swung, else 0. Bunts are the exception: aAB_AnySwing
    //only reports slap/charge/star swings, so every bunt reads 0 there and must be kept.
    u8 any_swing = PowerPC::MMU::HostRead_U8(guard, aAB_AnySwing);  // 0=No swing, 1=swing
    if (any_swing >= 1 || adjusted_swing == 4) {
        in_event.pitch->type_of_swing = adjusted_swing;
    }
    else {
        in_event.pitch->type_of_swing = 0;
    }

    std::cout << "SWING: Swing Type=" << std::to_string(swing_type) << " Star Swing=" << std::to_string(star_swing) 
              << " Miss type=" << std::to_string(miss_type) 
              << " AnySwing=" << std::to_string(PowerPC::MMU::HostRead_U8(guard, aAB_AnySwing)) << " Final=" << std::to_string(in_event.pitch->type_of_swing) << "\n";
}

void StatTracker::logContactResult(const Core::CPUThreadGuard& guard, Contact* in_contact){
    std::cout << "Logging Contact Result\n";

    u8 result = PowerPC::MMU::HostRead_U8(guard, aAB_ContactResult);

    //Log primary contact result (and secondary if possible)
    if (result == static_cast<u8>(BALL_RESULT_TYPE::LANDED) || result == static_cast<u8>(BALL_RESULT_TYPE::FIELDED)){
        in_contact->primary_contact_result = static_cast<u8>(result == static_cast<u8>(BALL_RESULT_TYPE::LANDED) ?
                                                             PRIMARY_CONTACT_RESULT::FAIR : PRIMARY_CONTACT_RESULT::FIELDED);
        in_contact->ball_x_pos.read_value(guard);
        in_contact->ball_y_pos.read_value(guard);
        in_contact->ball_z_pos.read_value(guard);

        //If fielded, log this as final fielder. If ball has been bobbled they will be logged as bobble
        in_contact->collect_fielder = logFielderWithBall(guard);
    }
    else if (result == static_cast<u8>(BALL_RESULT_TYPE::CAUGHT)){
        in_contact->primary_contact_result = static_cast<u8>(PRIMARY_CONTACT_RESULT::CAUGHT);
        in_contact->secondary_contact_result = static_cast<u8>(SECONDARY_CONTACT_RESULT::OUT_CAUGHT);

        //If the ball is caught, use the balls position from the frame before to avoid the ball_pos
        //from matching the fielders
        in_contact->ball_x_pos.set_value_to_prev();
        in_contact->ball_y_pos.set_value_to_prev();
        in_contact->ball_z_pos.set_value_to_prev();

        //Ball has been caught. Log this as final fielder. If ball has been bobbled they will be logged as bobble
        in_contact->collect_fielder = logFielderWithBall(guard);

        //Increment outs for that position for fielder
        m_fielder_tracker[!m_game_info.getCurrentEvent().half_inning].incrementOutForPosition(in_contact->collect_fielder->fielder_roster_loc, in_contact->collect_fielder->fielder_pos);
        //Indicate if fielder had been swapped for this batterid = 
        //fielding team is !half_inning
        in_contact->collect_fielder->fielder_swapped_for_batter = m_fielder_tracker[!m_game_info.getCurrentEvent().half_inning].wasFielderSwappedForBatter(in_contact->collect_fielder->fielder_roster_loc);

        std::cout << "Was fielder swapped. Team_id=" << std::to_string(!m_game_info.getCurrentEvent().half_inning) 
                  << " Fielder Roster=" << std::to_string(in_contact->collect_fielder->fielder_roster_loc)
                  << " Swapped=" << std::to_string(in_contact->collect_fielder->fielder_swapped_for_batter) << "\n";
    }
    else if (result == static_cast<u8>(BALL_RESULT_TYPE::FOUL)){ // Known bug: this will be true for foul or HR. Correct when adjusting secondary contact later
        in_contact->primary_contact_result = static_cast<u8>(PRIMARY_CONTACT_RESULT::FOUL);
        in_contact->secondary_contact_result = static_cast<u8>(SECONDARY_CONTACT_RESULT::FOUL);
        in_contact->ball_x_pos.read_value(guard);
        in_contact->ball_y_pos.read_value(guard);
        in_contact->ball_z_pos.read_value(guard);
    }
    else{
        in_contact->primary_contact_result = result;
        in_contact->secondary_contact_result = static_cast<u8>(SECONDARY_CONTACT_RESULT::NONE);
        in_contact->ball_x_pos.read_value(guard);
        in_contact->ball_y_pos.read_value(guard);
        in_contact->ball_z_pos.read_value(guard);
    }
}

void StatTracker::logFinalResults(const Core::CPUThreadGuard& guard, Event& in_event){

    //Indicate strikeout in the runner_batter
    if (in_event.result_of_atbat == static_cast<u8>(AT_BAT_RESULT::STRIKEOUT)){
        in_event.runner_batter->out_type = static_cast<u8>(OUT_TYPE::STRIKEOUT);
    }

    //On a walk or HBP the game moves the batter to first and pushes forced runners up a base after the play is over
    if (in_event.result_of_atbat == static_cast<u8>(AT_BAT_RESULT::WALK) ||
        in_event.result_of_atbat == static_cast<u8>(AT_BAT_RESULT::HIT_BY_PITCH)){
        in_event.runner_batter->result_base = 1;
        std::optional<Runner>* runners[] = {&in_event.runner_1, &in_event.runner_2, &in_event.runner_3};
        for (std::optional<Runner>* runner : runners){
            //The chain of forced runners ends at the first empty base
            if (!runner->has_value() || (*runner)->out_type != static_cast<u8>(OUT_TYPE::NONE)) { break; }
            //A runner who stole on the pitch may already be past the base they're forced to
            (*runner)->result_base = std::max<u8>((*runner)->result_base, (*runner)->initial_base + 1);
        }
    }

    if (in_event.pitch.has_value() && in_event.pitch->contact.has_value()){
        Contact* contact = &in_event.pitch->contact.value();
        //Fill in secondary result for contact
        if (in_event.result_of_atbat >= static_cast<u8>(AT_BAT_RESULT::SINGLE) &&
            in_event.result_of_atbat <= static_cast<u8>(AT_BAT_RESULT::DOUBLE_PLAY)){
            contact->secondary_contact_result = in_event.result_of_atbat;
            //A home run reads as foul in logContactResult. Keep any other value so a caught sac fly stays CAUGHT
            if (contact->primary_contact_result == static_cast<u8>(PRIMARY_CONTACT_RESULT::FOUL)){
                contact->primary_contact_result = static_cast<u8>(PRIMARY_CONTACT_RESULT::FAIR);
            }
        }
        else if (in_event.runner_batter->out_type == static_cast<u8>(OUT_TYPE::FORCE)){
            contact->secondary_contact_result = static_cast<u8>(SECONDARY_CONTACT_RESULT::OUT_FORCE);
        }
        else if (in_event.runner_batter->out_type == static_cast<u8>(OUT_TYPE::TAG)){
            contact->secondary_contact_result = static_cast<u8>(SECONDARY_CONTACT_RESULT::OUT_TAG);
        }
        else if (in_event.runner_batter->out_type == static_cast<u8>(OUT_TYPE::CAUGHT)){
            //The game can also call the batter out as caught without a catch (infield fly), so logContactResult can't set this alone
            contact->secondary_contact_result = static_cast<u8>(SECONDARY_CONTACT_RESULT::OUT_CAUGHT);
        }
        else if ((in_event.runner_batter->out_type == static_cast<u8>(OUT_TYPE::NONE)) &&
                 (in_event.result_of_atbat == static_cast<u8>(AT_BAT_RESULT::OUT_ON_PLAY))){
            contact->secondary_contact_result = static_cast<u8>(SECONDARY_CONTACT_RESULT::BATTER_SAFE_RUNNER_OUT);
        }
        else if (((in_event.result_of_atbat == static_cast<u8>(AT_BAT_RESULT::NONE)) ||
                  (in_event.result_of_atbat == static_cast<u8>(AT_BAT_RESULT::STRIKEOUT))) &&
                 (in_event.final_ball_result == static_cast<u8>(BALL_RESULT_TYPE::FOUL))){
            //The ball may have landed before the game called it foul, in which case logContactResult
            //saw it as LANDED. Result NONE alone isn't enough, a real hit can read NONE if the game
            //writes the result after aAB_PitchThrown clears, or if the play is cut off
            contact->primary_contact_result = static_cast<u8>(PRIMARY_CONTACT_RESULT::FOUL);
            contact->secondary_contact_result = static_cast<u8>(SECONDARY_CONTACT_RESULT::FOUL);

            //After a foul the game puts every runner back where they started, but logRunnerEvents logged where they ran to
            for (std::optional<Runner>* runner : {&in_event.runner_batter, &in_event.runner_1, &in_event.runner_2, &in_event.runner_3}){
                if (runner->has_value() && (*runner)->out_type == static_cast<u8>(OUT_TYPE::NONE)){
                    (*runner)->result_base = (*runner)->initial_base;
                }
            }
        }
    }

    //num_outs_during_play
    auto num_outs = in_event.num_outs_during_play.read_value(guard);
    //The game's count leaves out runners caught stealing or picked off, and some strikeouts
    u8 runner_outs = 0;
    for (std::optional<Runner>* runner : {&in_event.runner_batter, &in_event.runner_1, &in_event.runner_2, &in_event.runner_3}){
        if (runner->has_value() && (*runner)->out_type != static_cast<u8>(OUT_TYPE::NONE)) { ++runner_outs; }
    }
    if (runner_outs > num_outs){
        num_outs = runner_outs;
        in_event.num_outs_during_play.set_value(num_outs);
    }
    std::cout << "Num outs for play=" << std::to_string(num_outs) << "\n";
    m_fielder_tracker[!m_game_info.getCurrentEvent().half_inning].incrementBatterOutForPosition(num_outs);

    //If the runner got out at first (forced), increment outs for the fielder who first touched the ball
    if (in_event.runner_batter->out_type == static_cast<u8>(OUT_TYPE::FORCE)) {
        //First fielder to touch the ball
        Fielder* fielder;

        //If the fielder bobbled but the same fielder collected the ball OR there was no bobble, log single fielde
        if (in_event.pitch->contact->first_fielder.has_value()) { fielder = &in_event.pitch->contact->first_fielder.value(); }
        else {fielder = &in_event.pitch->contact->collect_fielder.value();}

        m_fielder_tracker[!m_game_info.getCurrentEvent().half_inning].incrementOutForPosition(fielder->fielder_roster_loc, fielder->fielder_pos);
    }
}

std::string StatTracker::getStatJsonPath(std::string prefix){
    std::string away_player_name;
    std::string home_player_name;
    if (m_game_info.away_port == m_game_info.team0_port) {
        away_player_name = m_game_info.team0_player.GetUsername();
        home_player_name = m_game_info.team1_player.GetUsername();
    }
    else{
        away_player_name = m_game_info.team1_player.GetUsername();
        home_player_name = m_game_info.team0_player.GetUsername();
    }

    std::time_t unix_time = std::time(nullptr);
    char datetime_c[256];
    std::strftime(datetime_c, sizeof(datetime_c), "%Y%m%dT%H%M%S", std::localtime(&unix_time));
    
    std::string file_name = prefix + datetime_c + "_" + away_player_name 
                   + "-Vs-" + home_player_name
                   + "_" + gameIDToHex(m_game_info.game_id) + ".json";

    std::string full_file_path = File::GetUserPath(D_MSSBFILES_IDX) + file_name;

    return full_file_path;
}

std::string StatTracker::getStatJSON(bool inDecode, bool hide_riokey){
    //TODO switch to IDs when submitting game
    std::string away_player_info = (inDecode || hide_riokey) ? m_game_info.getAwayTeamPlayer().GetUsername() : m_game_info.getAwayTeamPlayer().GetUserID();
    std::string home_player_info = (inDecode || hide_riokey) ? m_game_info.getHomeTeamPlayer().GetUsername() : m_game_info.getHomeTeamPlayer().GetUserID();

    std::stringstream json_stream;

    json_stream << "{\n";
    std::string stadium = (inDecode) ? "\"" + cStadiumIdToStadiumName.at(m_game_info.stadium) + "\"" : std::to_string(m_game_info.stadium);
    std::string start_date_time = (inDecode) ? m_game_info.start_local_date_time : m_game_info.start_unix_date_time;
    std::string end_date_time = (inDecode) ? m_game_info.end_local_date_time : m_game_info.end_unix_date_time;
    json_stream << "  \"GameID\": \"" << gameIDToHex(m_game_info.game_id) << "\",\n";
    json_stream << "  \"Date - Start\": \"" << start_date_time << "\",\n";
    json_stream << "  \"Date - End\": \"" << end_date_time << "\",\n";
    
    std::string tag_set_id_str = "-1";
    if (m_game_info.tag_set_id.has_value()){
        tag_set_id_str = std::to_string(m_game_info.tag_set_id.value());
    }
    json_stream << "  \"TagSetID\": " << tag_set_id_str << ",\n";
    json_stream << "  \"Netplay\": " << std::to_string(m_game_info.netplay) << ",\n";
    json_stream << "  \"Loaded from HUD\": " << std::to_string(m_game_info.fastResetFromHUD) << ",\n";
    json_stream << "  \"StadiumID\": " << decode("Stadium", m_game_info.stadium, inDecode) << ",\n";
    json_stream << "  \"Away Player\": \"" << away_player_info << "\",\n"; //TODO MAKE THIS AN ID
    json_stream << "  \"Home Player\": \"" << home_player_info << "\",\n";

    json_stream << "  \"Away Score\": " << std::dec << m_game_info.away_score << ",\n";
    json_stream << "  \"Home Score\": " << std::dec << m_game_info.home_score << ",\n";

    json_stream << "  \"Innings Selected\": " << std::to_string(m_game_info.innings_selected) << ",\n";
    json_stream << "  \"Innings Played\": " << std::to_string(m_game_info.innings_played) << ",\n";
    json_stream << "  \"Quitter Team\": " << decode("QuitterTeam", m_game_info.quitter_team, inDecode) << ",\n";

    json_stream << "  \"Average Ping\": " << std::to_string(m_game_info.avg_ping) << ",\n";
    json_stream << "  \"Lag Spikes\": " << std::to_string(m_game_info.lag_spikes) << ",\n";
    json_stream << "  \"Version\": \"" << Common::GetRioRevStr() << "\",\n";

    json_stream << "  \"Character Game Stats\": {\n";

    //Defensive Stats
    for (int team=0; team < cNumOfTeams; ++team){
        u8 captain_roster_loc;
        if (team == 0){
            captain_roster_loc = (m_game_info.away_port == m_game_info.team0_port) ? m_game_info.team0_captain_roster_loc : m_game_info.team1_captain_roster_loc;
        }
        else{ // team == 1
            captain_roster_loc = (m_game_info.home_port == m_game_info.team0_port) ? m_game_info.team0_captain_roster_loc : m_game_info.team1_captain_roster_loc;
        }

        std::string team_string = (team == 0) ? "Away" : "Home";

        for (int roster=0; roster < cRosterSize; ++roster){
            CharacterSummary& char_summary = m_game_info.character_summaries[team][roster];
            
            // team integer home or away
            std::string label = "\"" + team_string + " Roster " + std::to_string(roster) + "\": ";
            json_stream << "    " << label << "{\n";
            json_stream << "      \"Team\": \""        << std::to_string(team) << "\",\n";
            json_stream << "      \"RosterID\": "      << std::to_string(roster) << ",\n";
            json_stream << "      \"CharID\": "        << decode("Character", char_summary.char_id, inDecode) << ",\n";
            json_stream << "      \"Superstar\": "     << std::to_string(char_summary.is_starred) << ",\n";
            json_stream << "      \"Captain\": "       << std::to_string(roster == captain_roster_loc) << ",\n";
            json_stream << "      \"Fielding Hand\": " << decode("Hand", char_summary.fielding_hand, inDecode) << ",\n";
            json_stream << "      \"Batting Hand\": "  << decode("Hand", char_summary.batting_hand, inDecode) << ",\n";

            //=== Defensive Stats ===
            EndGameRosterDefensiveStats& def_stat = char_summary.end_game_defensive_stats;
            json_stream << "      \"Defensive Stats\": {\n";
            json_stream << "        \"Batters Faced\": "       << std::to_string(def_stat.batters_faced) << ",\n";
            json_stream << "        \"Runs Allowed\": "        << std::dec << def_stat.runs_allowed << ",\n";
            json_stream << "        \"Earned Runs\": "        << std::dec << def_stat.earned_runs << ",\n";
            json_stream << "        \"Batters Walked\": "      << def_stat.batters_walked << ",\n";
            json_stream << "        \"Batters Hit\": "         << def_stat.batters_hit << ",\n";
            json_stream << "        \"Hits Allowed\": "        << def_stat.hits_allowed << ",\n";
            json_stream << "        \"HRs Allowed\": "         << def_stat.homeruns_allowed << ",\n";
            json_stream << "        \"Pitches Thrown\": "      << def_stat.pitches_thrown << ",\n";
            json_stream << "        \"Stamina\": "             << def_stat.stamina << ",\n";
            json_stream << "        \"Was Pitcher\": "         << std::to_string(def_stat.was_pitcher) << ",\n";
            json_stream << "        \"Strikeouts\": "          << std::to_string(def_stat.strike_outs) << ",\n";
            json_stream << "        \"Star Pitches Thrown\": " << std::to_string(def_stat.star_pitches_thrown) << ",\n";
            json_stream << "        \"Big Plays\": "           << std::to_string(def_stat.big_plays) << ",\n";
            json_stream << "        \"Outs Pitched\": "        << std::to_string(def_stat.outs_pitched) << ",\n";
            json_stream << "        \"Batters Per Position\": [\n";

            if (m_fielder_tracker[team].battersAtAnyPosition(roster, 0)){
                json_stream << "          {\n";
                for (int pos = 0; pos < cNumOfPositions; ++pos) {
                    if (m_fielder_tracker[team].fielder_map[roster].batter_count_by_position[pos] > 0){
                        std::string comma = (m_fielder_tracker[team].battersAtAnyPosition(roster, pos+1)) ? "," : "";
                        json_stream << "            \"" << cPosition.at(pos) << "\": " << std::to_string(m_fielder_tracker[team].fielder_map[roster].batter_count_by_position[pos]) << comma << "\n";
                    }
                }
                json_stream << "          }\n";
            }
            json_stream << "        ],\n";

            json_stream << "        \"Batter Outs Per Position\": [\n";
            if (m_fielder_tracker[team].batterOutsAtAnyPosition(roster, 0)){
                json_stream << "          {\n";
                for (int pos = 0; pos < cNumOfPositions; ++pos) {
                    if (m_fielder_tracker[team].fielder_map[roster].batter_outs_by_position[pos] > 0){
                        std::string comma = (m_fielder_tracker[team].batterOutsAtAnyPosition(roster, pos+1)) ? "," : "";
                        json_stream << "            \"" << cPosition.at(pos) << "\": " << std::to_string(m_fielder_tracker[team].fielder_map[roster].batter_outs_by_position[pos]) << comma << "\n";
                    }
                }
                json_stream << "          }\n";
            }
            json_stream << "        ],\n";

            json_stream << "        \"Outs Per Position\": [\n";
            if (m_fielder_tracker[team].outsAtAnyPosition(roster, 0)){
                json_stream << "          {\n";
                for (int pos = 0; pos < cNumOfPositions; ++pos) {
                    if (m_fielder_tracker[team].fielder_map[roster].out_count_by_position[pos] > 0){
                        std::string comma = (m_fielder_tracker[team].outsAtAnyPosition(roster, pos+1)) ? "," : "";
                        json_stream << "            \"" << cPosition.at(pos) << "\": " << std::to_string(m_fielder_tracker[team].fielder_map[roster].out_count_by_position[pos]) << comma << "\n";
                    }
                }
                json_stream << "          }\n";
            }
            json_stream << "        ]\n";
            json_stream << "      },\n";

            //=== Offensive Stats ===
            EndGameRosterOffensiveStats& of_stat = char_summary.end_game_offensive_stats;
            json_stream << "      \"Offensive Stats\": {\n";
            json_stream << "        \"At Bats\": "          << std::to_string(of_stat.at_bats) << ",\n";
            json_stream << "        \"Hits\": "             << std::to_string(of_stat.hits) << ",\n";
            json_stream << "        \"Singles\": "          << std::to_string(of_stat.singles) << ",\n";
            json_stream << "        \"Doubles\": "          << std::to_string(of_stat.doubles) << ",\n";
            json_stream << "        \"Triples\": "          << std::to_string(of_stat.triples) << ",\n";
            json_stream << "        \"Homeruns\": "         << std::to_string(of_stat.homeruns) << ",\n";
            json_stream << "        \"Successful Bunts\": " << std::to_string(of_stat.successful_bunts) << ",\n";
            json_stream << "        \"Sac Flys\": "         << std::to_string(of_stat.sac_flys) << ",\n";
            json_stream << "        \"Strikeouts\": "       << std::to_string(of_stat.strikouts) << ",\n";
            json_stream << "        \"Walks (4 Balls)\": "  << std::to_string(of_stat.walks_4balls) << ",\n";
            json_stream << "        \"Walks (Hit)\": "      << std::to_string(of_stat.walks_hit) << ",\n";
            json_stream << "        \"RBI\": "              << std::to_string(of_stat.rbi) << ",\n";
            json_stream << "        \"Bases Stolen\": "     << std::to_string(of_stat.bases_stolen) << ",\n";
            json_stream << "        \"Star Hits\": "        << std::to_string(of_stat.star_hits) << "\n";
            json_stream << "      }\n";
            std::string commas = ((roster == 8) && (team ==1)) ? "" : ",";
            json_stream << "    }" << commas << "\n";
        }
    }
    json_stream << "  },\n";
    //=== Events === 
    json_stream << "  \"Events\": [\n";
    for (auto event_map_iter = m_game_info.events.begin(); event_map_iter != m_game_info.events.end(); event_map_iter++) {
        u16 event_num = event_map_iter->first;
        Event& event = event_map_iter->second;

        //Don't log events with inning == 0. Means game has crashed/quit and this is an empty event
        if (event.inning == 0) {
            continue;
        }

        json_stream << "    {\n";
        json_stream << "      \"Event Num\": "               << std::to_string(event_num) << ",\n";
        json_stream << "      \"Inning\": "                  << std::to_string(event.inning) << ",\n";
        json_stream << "      \"Half Inning\": "             << std::to_string(event.half_inning) << ",\n";
        json_stream << "      \"Away Score\": "              << std::dec << event.away_score << ",\n";
        json_stream << "      \"Home Score\": "              << std::dec << event.home_score << ",\n";
        json_stream << "      \"Balls\": "                   << std::to_string(event.balls) << ",\n";
        json_stream << "      \"Strikes\": "                 << std::to_string(event.strikes) << ",\n";
        json_stream << "      \"Outs\": "                    << std::to_string(event.outs) << ",\n";
        json_stream << "      \"Star Chance\": "             << std::to_string(event.is_star_chance) << ",\n";
        json_stream << "      \"Away Stars\": "              << std::to_string(event.away_stars) << ",\n";
        json_stream << "      \"Home Stars\": "              << std::to_string(event.home_stars) << ",\n";
        json_stream << "      \"Pitcher Stamina\": "         << std::to_string(event.pitcher_stamina) << ",\n";
        json_stream << "      \"Chemistry Links on Base\": " << std::to_string(event.chem_links_ob) << ",\n";
        json_stream << "      \"Pitcher Roster Loc\": "      << std::to_string(event.pitcher_roster_loc) << ",\n";
        json_stream << "      \"Batter Roster Loc\": "       << std::to_string(event.batter_roster_loc) << ",\n";
        json_stream << "      \"Catcher Roster Loc\": "       << std::to_string(event.catcher_roster_loc) << ",\n";
        json_stream << "      \"RBI\": "                     << std::to_string(event.rbi) << ",\n";
        json_stream << "      \"" << event.num_outs_during_play.name << "\": " << event.num_outs_during_play.get_key_value_string().second << ",\n";
        json_stream << "      \"Dead Ball Reason\": "        << decode("DeadBallReason", event.dead_ball_reason, inDecode) << ",\n";
        json_stream << "      \"Result of AB\": "            << decode("AtBatResult", event.result_of_atbat, inDecode) << ",\n";

        //=== Runners ===
        //Build vector of <Runner*, Label/Name>
        std::vector<std::pair<Runner*, std::string>> runners;
        if (event.runner_batter) {
            runners.push_back({&event.runner_batter.value(), "Batter"});
        }
        if (event.runner_1) {
            runners.push_back({&event.runner_1.value(), "1B"});
        }
        if (event.runner_2) {
            runners.push_back({&event.runner_2.value(), "2B"});
        }
        if (event.runner_3) {
            runners.push_back({&event.runner_3.value(), "3B"});
        }

        for (auto runner = runners.begin(); runner != runners.end(); runner++){
            Runner* runner_info = runner->first;
            std::string& label = runner->second;

            json_stream << "      \"Runner " << label << "\": {\n";
            json_stream << "        \"Runner Roster Loc\": "   << std::to_string(runner_info->roster_loc) << ",\n";
            json_stream << "        \"Runner Char Id\": "      << decode("Character", runner_info->char_id, inDecode) << ",\n";
            json_stream << "        \"Runner Initial Base\": " << std::to_string(runner_info->initial_base) << ",\n";
            json_stream << "        \"Out Type\": "            << decode("Out", runner_info->out_type, inDecode) << ",\n";
            json_stream << "        \"Out Location\": "        << std::to_string(runner_info->out_location) << ",\n";
            //json_stream << "        \"Runner Basepath Location\": "  << std::to_string(runner_info->basepath_location) << ",\n";
            json_stream << "        \"Steal\": "               << decode("Steal", runner_info->steal, inDecode) << ",\n";
            json_stream << "        \"Runner Result Base\": "  << std::to_string(runner_info->result_base) << "\n";
            std::string comma = (std::next(runner) == runners.end() && !event.pitch.has_value()) ? "" : ",";
            json_stream << "      }" << comma << "\n";
        }


        //=== Pitch ===
        if (event.pitch.has_value()){
            Pitch* pitch = &event.pitch.value();
            json_stream << "      \"Pitch\": {\n";
            json_stream << "        \"Pitcher Team Id\": "    << std::to_string(pitch->pitcher_team_id) << ",\n";
            json_stream << "        \"Pitcher Char Id\": "    << decode("Character", pitch->pitcher_char_id, inDecode) << ",\n";
            json_stream << "        \"Pitch Type\": "         << decode("Pitch", pitch->pitch_type, inDecode) << ",\n";
            json_stream << "        \"Charge Type\": "        << decode("ChargePitch", pitch->charge_type, inDecode) << ",\n";
            json_stream << "        \"Star Pitch\": "         << std::to_string(pitch->star_pitch) << ",\n";
            json_stream << "        \"Pitch Speed\": "        << std::to_string(pitch->pitch_speed) << ",\n";
            json_stream << "        \"Ball Position - Strikezone\": "   << floatConverter(pitch->ball_z_strike_vs_ball) << ",\n";
            json_stream << "        \"In Strikezone\": "      << std::to_string(pitch->ball_in_strikezone) << ",\n";
            json_stream << "        \"" << pitch->bat_contact_x_pos.name << "\": " << floatConverter(pitch->bat_contact_x_pos.get_value()) << ",\n";
            json_stream << "        \"" << pitch->bat_contact_z_pos.name << "\": " << floatConverter(pitch->bat_contact_z_pos.get_value()) << ",\n";
            json_stream << "        \"DB\": "                 << std::to_string(pitch->db) << ",\n";
            json_stream << "        \"Type of Swing\": "      << decode("Swing", pitch->type_of_swing, inDecode);
            
            //=== Contact ===
            if (pitch->contact.has_value() && pitch->contact->type_of_contact.get_value() != 0xFF){
                json_stream << ",\n";

                Contact* contact = &pitch->contact.value();
                json_stream << "        \"Contact\": {\n";
                json_stream << "          \"" << contact->type_of_contact.name << "\":" << decode("Contact", contact->type_of_contact.get_value(), inDecode) << ",\n";
                json_stream << "          \"" << contact->charge_power_up.name << "\": " << floatConverter(contact->charge_power_up.get_value()) << ",\n";
                json_stream << "          \"" << contact->charge_power_down.name << "\": " << floatConverter(contact->charge_power_down.get_value()) << ",\n";
                json_stream << "          \"" << contact->moon_shot.name << "\": " << decode("MoonShot", contact->moon_shot.get_value(), inDecode) << ",\n";
                json_stream << "          \"" << contact->input_direction_push_pull.name << "\": " << decode("Stick", contact->input_direction_push_pull.get_value(), inDecode) << ",\n";
                json_stream << "          \"" << contact->input_direction_stick.name << "\": " << decode("StickVec", contact->input_direction_stick.get_value(), inDecode) << ",\n";
                json_stream << "          \"" << contact->frame_of_swing.name << "\": \"" << std::dec << contact->frame_of_swing.get_value() << "\",\n";

                json_stream << "          \"" << contact->power.name << "\": \"" << std::dec << contact->power.get_value() <<"\",\n";
                json_stream << "          \"" << contact->vert_angle.name << "\": \"" << std::dec << contact->vert_angle.get_value() << "\",\n";
                json_stream << "          \"" << contact->horiz_angle.name << "\": \"" << std::dec << contact->horiz_angle.get_value() << "\",\n";

                json_stream << "          \"" << contact->contact_absolute.name << "\": " << floatConverter(contact->contact_absolute.get_value()) << ",\n";
                json_stream << "          \"" << contact->contact_quality.name << "\": " << floatConverter(contact->contact_quality.get_value()) << ",\n";
                
                json_stream << "          \"" << contact->rng1.name << "\": \"" << std::dec << contact->rng1.get_value() << "\",\n";
                json_stream << "          \"" << contact->rng2.name << "\": \"" << std::dec << contact->rng2.get_value() << "\",\n";
                json_stream << "          \"" << contact->rng3.name << "\": \"" << std::dec << contact->rng3.get_value() << "\",\n";

                json_stream << "          \"" << contact->ball_x_velo.name << "\": " << floatConverter(contact->ball_x_velo.get_value()) << ",\n";
                json_stream << "          \"" << contact->ball_y_velo.name << "\": " << floatConverter(contact->ball_y_velo.get_value()) << ",\n";
                json_stream << "          \"" << contact->ball_z_velo.name << "\": " << floatConverter(contact->ball_z_velo.get_value()) << ",\n";

                json_stream << "          \"" << contact->ball_contact_x_pos.name << "\": " << floatConverter(contact->ball_contact_x_pos.get_value()) << ",\n";
                json_stream << "          \"" << contact->ball_contact_z_pos.name << "\": " << floatConverter(contact->ball_contact_z_pos.get_value()) << ",\n";
                                
                json_stream << "          \"" << contact->ball_x_pos.name << "\": " << floatConverter(contact->ball_x_pos.get_value()) << ",\n";
                json_stream << "          \"" << contact->ball_y_pos.name << "\": " << floatConverter(contact->ball_y_pos.get_value()) << ",\n";
                json_stream << "          \"" << contact->ball_z_pos.name << "\": " << floatConverter(contact->ball_z_pos.get_value()) << ",\n";

                json_stream << "          \"" << contact->ball_max_height.name << "\": " << floatConverter(contact->ball_max_height.get_value()) << ",\n";
                json_stream << "          \"" << contact->ball_hang_time.name << "\": \"" << std::dec << contact->ball_hang_time.get_value() << "\",\n";
                json_stream << "          \"Contact Result - Primary\": "         << decode("PrimaryContactResult", contact->primary_contact_result, inDecode) << ",\n";
                json_stream << "          \"Contact Result - Secondary\": "       << decode("SecondaryContactResult", contact->secondary_contact_result, inDecode);

                //=== Fielder ===
                //TODO could be reworked
                if (contact->first_fielder.has_value() || contact->collect_fielder.has_value()){
                    json_stream << ",\n";

                    //First fielder to touch the ball
                    Fielder* fielder;

                    //If the fielder bobbled but the same fielder collected the ball OR there was no bobble, log single fielder
                    
                    if (contact->first_fielder.has_value()) { fielder = &contact->first_fielder.value(); }
                    else {fielder = &contact->collect_fielder.value();}

                    json_stream << "          \"First Fielder\": {\n";
                    json_stream << "            \"Fielder Roster Location\": " << std::to_string(fielder->fielder_roster_loc) << ",\n";
                    json_stream << "            \"Fielder Position\": "        << decode("Position", fielder->fielder_pos, inDecode) << ",\n";
                    json_stream << "            \"Fielder Character\": "       << decode("Character", fielder->fielder_char_id, inDecode) << ",\n";
                    json_stream << "            \"Fielder Action\": "          << decode("Action", fielder->fielder_action, inDecode) << ",\n";
                    json_stream << "            \"Fielder Jump\": "            << std::to_string(fielder->fielder_jump) << ",\n";
                    json_stream << "            \"Fielder Swap\": "            << std::to_string(fielder->fielder_swapped_for_batter) << ",\n";
                    json_stream << "            \"Fielder Manual Selected\": " << decode("ManualSelect", fielder->fielder_manual_select_arg, inDecode) << ",\n";
                    json_stream << "            \"Fielder Position - X\": "    << floatConverter(fielder->fielder_x_pos) << ",\n";
                    json_stream << "            \"Fielder Position - Y\": "    << floatConverter(fielder->fielder_y_pos) << ",\n";
                    json_stream << "            \"Fielder Position - Z\": "    << floatConverter(fielder->fielder_z_pos) << ",\n";
                    json_stream << "            \"Fielder Bobble\": "          << decode("Bobble", fielder->bobble, inDecode) << "\n";
                    json_stream << "          }\n";
                    /*
                    else if (contact->first_fielder.has_value() 
                            && (contact->first_fielder->fielder_roster_loc != contact->collect_fielder->fielder_roster_loc)) {
                        
                        Fielder* first_fielder  = &contact->first_fielder.value();
                        Fielder* second_fielder = &contact->collect_fielder.value();

                        json_stream << "          \"First Fielder\": {\n";
                        json_stream << "            \"Fielder Roster Location\": " << std::to_string(first_fielder->fielder_roster_loc) << ",\n";
                        json_stream << "            \"Fielder Position\": "        << std::to_string(first_fielder->fielder_pos) << ",\n";
                        json_stream << "            \"Fielder Character\": "       << std::to_string(first_fielder->fielder_char_id) << ",\n";
                        json_stream << "            \"Fielder Action\": "          << std::to_string(first_fielder->fielder_action) << ",\n";
                        json_stream << "            \"Fielder Swap\": "            << std::to_string(first_fielder->fielder_swapped_for_batter) << ",\n";
                        json_stream << "            \"Fielder Position - X\": "    << floatConverter(first_fielder->fielder_x_pos) << ",\n";
                        json_stream << "            \"Fielder Position - Y\": "    << floatConverter(first_fielder->fielder_y_pos) << ",\n";
                        json_stream << "            \"Fielder Position - Z\": "    << floatConverter(first_fielder->fielder_z_pos) << ",\n";
                        json_stream << "            \"Fielder Bobble\": "          << std::to_string(first_fielder->bobble) << "\n";
                        json_stream << "          },\n";
                        json_stream << "          \"Second Fielder\": {\n";
                        json_stream << "            \"Fielder Roster Location\": " << std::to_string(second_fielder->fielder_roster_loc) << ",\n";
                        json_stream << "            \"Fielder Position\": "        << std::to_string(second_fielder->fielder_pos) << ",\n";
                        json_stream << "            \"Fielder Character\": "       << std::to_string(second_fielder->fielder_char_id) << ",\n";
                        json_stream << "            \"Fielder Action\": "          << std::to_string(second_fielder->fielder_action) << ",\n";
                        json_stream << "            \"Fielder Swap\": "            << std::to_string(second_fielder->fielder_swapped_for_batter) << ",\n";
                        json_stream << "            \"Fielder Position - X\": "    << floatConverter(second_fielder->fielder_x_pos) << ",\n";
                        json_stream << "            \"Fielder Position - Y\": "    << floatConverter(second_fielder->fielder_y_pos) << ",\n";
                        json_stream << "            \"Fielder Position - Z\": "    << floatConverter(second_fielder->fielder_z_pos) << ",\n";
                        json_stream << "            \"Fielder Bobble\": "          << std::to_string(second_fielder->bobble) << "\n";
                        json_stream << "          }\n";
                    }
                    */
                }
                else{ //Finish contact section
                    json_stream << "\n";
                }
                json_stream << "        }\n";
            }
            else { //Finish pitch section
                json_stream << "\n";
            }
            json_stream << "      }\n";
        }

        std::string end_comma = (std::next(event_map_iter) !=  m_game_info.events.end()) ? "," : "";
        json_stream << "    }" << end_comma << "\n";
    }

    json_stream << "  ]\n";
    json_stream << "}\n";

    return json_stream.str();
}

std::string StatTracker::getHUDJSON(std::string in_event_num, Event& in_curr_event, std::optional<Event> in_prev_event, bool inDecode){
    std::stringstream json_stream;

    if (in_curr_event.inning == 0) {
        return "{}";
    }

    json_stream << "{\n";

    // The client that wrote this HUD, spelled as in the stat files. Readers decode some labels
    // differently by version (2.3.0 writes GameID in hex where earlier clients wrote decimal),
    // and without this they have to guess it from the stat files beside the HUD.
    json_stream << "  \"Version\": \"" << Common::GetRioRevStr() << "\",\n";
    json_stream << "  \"GameID\": \"" << gameIDToHex(m_game_info.game_id) << "\",\n";
    std::string tag_set_id_str = "-1";
    if (m_game_info.tag_set_id.has_value()){
        tag_set_id_str = std::to_string(m_game_info.tag_set_id.value());
    }
    json_stream << "  \"TagSetID\": " << tag_set_id_str << ",\n";
    json_stream << "  \"Loaded from HUD\": " << std::to_string(m_game_info.fastResetFromHUD) << ",\n";
    json_stream << "  \"StadiumID\": " << decode("Stadium", m_game_info.stadium, inDecode) << ",\n";
    json_stream << "  \"Innings Selected\": " << std::to_string(m_game_info.innings_selected) << ",\n";
    json_stream << "  \"First Batting Team\": " << std::to_string(m_game_info.first_batting_team) << ",\n";
    json_stream << "  \"Star Skills On\": "      << std::to_string(m_game_info.star_skills_on) << ",\n";
    json_stream << "  \"Mercy On\": "            << std::to_string(m_game_info.mercy_on) << ",\n";
    json_stream << "  \"Away Logo\": "         << decode("Logo", m_game_info.away_logo, inDecode) << ",\n";
    json_stream << "  \"Home Logo\": "         << decode("Logo", m_game_info.home_logo, inDecode) << ",\n";
    json_stream << "  \"Event Num\": \""             << in_event_num << "\",\n";
    json_stream << "  \"Away Player\": \""           << m_game_info.getAwayTeamPlayer().GetUsername() << "\",\n";
    json_stream << "  \"Home Player\": \""           << m_game_info.getHomeTeamPlayer().GetUsername() << "\",\n";
    json_stream << "  \"Away Port\": "               << std::to_string(m_game_info.away_port) << ",\n";
    json_stream << "  \"Home Port\": "               << std::to_string(m_game_info.home_port) << ",\n";
    json_stream << "  \"Inning\": "                  << std::to_string(in_curr_event.inning) << ",\n";
    json_stream << "  \"Half Inning\": "             << std::to_string(in_curr_event.half_inning) << ",\n";
    json_stream << "  \"Away Score\": "              << std::dec << in_curr_event.away_score << ",\n";
    json_stream << "  \"Home Score\": "              << std::dec << in_curr_event.home_score << ",\n";
    json_stream << "  \"Away Hits\": "               << std::dec << in_curr_event.away_hits << ",\n";
    json_stream << "  \"Home Hits\": "               << std::dec << in_curr_event.home_hits << ",\n";

    json_stream << "  \"Away Inning Scores\": [";
    for (u8 i = 0; i < in_curr_event.inning && i < 18; ++i) {
        json_stream << in_curr_event.away_inning_scores[i];
        if (i < std::min<int>(in_curr_event.inning, 18) - 1) json_stream << ", ";
    }
    json_stream << "],\n";

    json_stream << "  \"Home Inning Scores\": [";
    for (u8 i = 0; i < in_curr_event.inning && i < 18; ++i) {
        json_stream << in_curr_event.home_inning_scores[i];
        if (i < std::min<int>(in_curr_event.inning, 18) - 1) json_stream << ", ";
    }
    json_stream << "],\n";

    json_stream << "  \"Balls\": "                   << std::to_string(in_curr_event.balls) << ",\n";
    json_stream << "  \"Strikes\": "                 << std::to_string(in_curr_event.strikes) << ",\n";
    json_stream << "  \"Outs\": "                    << std::to_string(in_curr_event.outs) << ",\n";
    json_stream << "  \"Star Chance\": "             << std::to_string(in_curr_event.is_star_chance) << ",\n";
    json_stream << "  \"Away Stars\": "              << std::to_string(in_curr_event.away_stars) << ",\n";
    json_stream << "  \"Home Stars\": "              << std::to_string(in_curr_event.home_stars) << ",\n";
    json_stream << "  \"Pitcher Stamina\": "         << std::to_string(in_curr_event.pitcher_stamina) << ",\n";
    json_stream << "  \"Chemistry Links on Base\": " << std::to_string(in_curr_event.chem_links_ob) << ",\n";
    json_stream << "  \"" << in_curr_event.num_outs_during_play.name << "\": " << in_curr_event.num_outs_during_play.get_key_value_string().second << ",\n";
    json_stream << "  \"Pitcher Roster Loc\": "        << std::to_string(in_curr_event.pitcher_roster_loc) << ",\n";
    json_stream << "  \"Batter Roster Loc\": "         << std::to_string(in_curr_event.batter_roster_loc) << ",\n";
    json_stream << "  \"Away Batter Roster Loc\": "    << std::to_string(in_curr_event.away_batter_roster_loc) << ",\n";
    json_stream << "  \"Home Batter Roster Loc\": "    << std::to_string(in_curr_event.home_batter_roster_loc) << ",\n";

    for (int team=0; team < 2; ++team){
        for (int roster=0; roster < cRosterSize; ++roster){

            u8 captain_roster_loc = 0;
            if (team == 0){
                captain_roster_loc = (m_game_info.away_port == m_game_info.team0_port) ? m_game_info.team0_captain_roster_loc : m_game_info.team1_captain_roster_loc;
            }
            else{ // team == 1
                captain_roster_loc = (m_game_info.home_port == m_game_info.team0_port) ? m_game_info.team0_captain_roster_loc : m_game_info.team1_captain_roster_loc;
            }

            std::string team_string = (team == 0) ? "Away" : "Home";

            CharacterSummary& char_summary = m_game_info.character_summaries[team][roster];
            std::string label = "\"" + team_string + " Roster " + std::to_string(roster) + "\": ";
            json_stream << "  " << label << "{\n";
            json_stream << "    \"Team\": \""        << std::to_string(team) << "\",\n";
            json_stream << "    \"RosterID\": "      << std::to_string(roster) << ",\n";
            json_stream << "    \"CharID\": "        << decode("Character", char_summary.char_id, inDecode) << ",\n";
            json_stream << "    \"Superstar\": "     << std::to_string(char_summary.is_starred) << ",\n";
            json_stream << "    \"Captain\": "       << std::to_string(roster == captain_roster_loc) << ",\n";
            json_stream << "    \"Fielding Hand\": " << decode("Hand", char_summary.fielding_hand, inDecode) << ",\n";
            json_stream << "    \"Batting Hand\": "  << decode("Hand", char_summary.batting_hand, inDecode) << ",\n";
            json_stream << "    \"Fielding Position\": " << decode("Position", m_fielder_tracker[team].fielder_map[roster].current_pos, inDecode) << ",\n";

            //=== Defensive Stats ===
            EndGameRosterDefensiveStats& def_stat = char_summary.end_game_defensive_stats;
            json_stream << "    \"Defensive Stats\": {\n";
            json_stream << "      \"Batters Faced\": "       << std::to_string(def_stat.batters_faced) << ",\n";
            json_stream << "      \"Runs Allowed\": "        << std::dec << def_stat.runs_allowed << ",\n";
            json_stream << "      \"Earned Runs\": "        << std::dec << def_stat.earned_runs << ",\n";
            json_stream << "      \"Batters Walked\": "      << def_stat.batters_walked << ",\n";
            json_stream << "      \"Batters Hit\": "         << def_stat.batters_hit << ",\n";
            json_stream << "      \"Hits Allowed\": "        << def_stat.hits_allowed << ",\n";
            json_stream << "      \"HRs Allowed\": "         << def_stat.homeruns_allowed << ",\n";
            json_stream << "      \"Pitches Thrown\": "      << def_stat.pitches_thrown << ",\n";
            json_stream << "      \"Stamina\": "             << def_stat.stamina << ",\n";
            json_stream << "      \"Was Pitcher\": "         << std::to_string(def_stat.was_pitcher) << ",\n";
            json_stream << "      \"Strikeouts\": "          << std::to_string(def_stat.strike_outs) << ",\n";
            json_stream << "      \"Star Pitches Thrown\": " << std::to_string(def_stat.star_pitches_thrown) << ",\n";
            json_stream << "      \"Big Plays\": "           << std::to_string(def_stat.big_plays) << ",\n";
            json_stream << "      \"Outs Pitched\": "        << std::to_string(def_stat.outs_pitched) << ",\n";
            json_stream << "      \"Batters Per Position\": [\n";

            if (m_fielder_tracker[team].battersAtAnyPosition(roster, 0)){
                json_stream << "        {\n";
                for (int pos = 0; pos < cNumOfPositions; ++pos) {
                    if (m_fielder_tracker[team].fielder_map[roster].batter_count_by_position[pos] > 0){
                        std::string comma = (m_fielder_tracker[team].battersAtAnyPosition(roster, pos+1)) ? "," : "";
                        json_stream << "            \"" << cPosition.at(pos) << "\": " << std::to_string(m_fielder_tracker[team].fielder_map[roster].batter_count_by_position[pos]) << comma << "\n";
                    }
                }
                json_stream << "        }\n";
            }
            json_stream << "      ],\n";

            json_stream << "      \"Batter Outs Per Position\": [\n";
            if (m_fielder_tracker[team].batterOutsAtAnyPosition(roster, 0)){
                json_stream << "        {\n";
                for (int pos = 0; pos < cNumOfPositions; ++pos) {
                    if (m_fielder_tracker[team].fielder_map[roster].batter_outs_by_position[pos] > 0){
                        std::string comma = (m_fielder_tracker[team].batterOutsAtAnyPosition(roster, pos+1)) ? "," : "";
                        json_stream << "            \"" << cPosition.at(pos) << "\": " << std::to_string(m_fielder_tracker[team].fielder_map[roster].batter_outs_by_position[pos]) << comma << "\n";
                    }
                }
                json_stream << "        }\n";
            }
            json_stream << "      ],\n";

            json_stream << "      \"Outs Per Position\": [\n";
            if (m_fielder_tracker[team].outsAtAnyPosition(roster, 0)){
                json_stream << "        {\n";
                for (int pos = 0; pos < cNumOfPositions; ++pos) {
                    if (m_fielder_tracker[team].fielder_map[roster].out_count_by_position[pos] > 0){
                        std::string comma = (m_fielder_tracker[team].outsAtAnyPosition(roster, pos+1)) ? "," : "";
                        json_stream << "            \"" << cPosition.at(pos) << "\": " << std::to_string(m_fielder_tracker[team].fielder_map[roster].out_count_by_position[pos]) << comma << "\n";
                    }
                }
                json_stream << "        }\n";
            }
            json_stream << "      ]\n";
            json_stream << "    },\n";

            //=== Offensive Stats ===
            EndGameRosterOffensiveStats& of_stat = char_summary.end_game_offensive_stats;
            json_stream << "    \"Offensive Stats\": {\n";
            json_stream << "      \"At Bats\": "          << std::to_string(of_stat.at_bats) << ",\n";
            json_stream << "      \"Hits\": "             << std::to_string(of_stat.hits) << ",\n";
            json_stream << "      \"Singles\": "          << std::to_string(of_stat.singles) << ",\n";
            json_stream << "      \"Doubles\": "          << std::to_string(of_stat.doubles) << ",\n";
            json_stream << "      \"Triples\": "          << std::to_string(of_stat.triples) << ",\n";
            json_stream << "      \"Homeruns\": "         << std::to_string(of_stat.homeruns) << ",\n";
            json_stream << "      \"Successful Bunts\": " << std::to_string(of_stat.successful_bunts) << ",\n";
            json_stream << "      \"Sac Flys\": "         << std::to_string(of_stat.sac_flys) << ",\n";
            json_stream << "      \"Strikeouts\": "       << std::to_string(of_stat.strikouts) << ",\n";
            json_stream << "      \"Walks (4 Balls)\": "  << std::to_string(of_stat.walks_4balls) << ",\n";
            json_stream << "      \"Walks (Hit)\": "      << std::to_string(of_stat.walks_hit) << ",\n";
            json_stream << "      \"RBI\": "              << std::to_string(of_stat.rbi) << ",\n";
            json_stream << "      \"Bases Stolen\": "     << std::to_string(of_stat.bases_stolen) << ",\n";
            json_stream << "      \"Star Hits\": "        << std::to_string(of_stat.star_hits) << "\n";
            json_stream << "    }\n";
            json_stream << "  },\n";
        }
    }

    //=== Runners ===
    //Build vector of <Runner*, Label/Name>
    std::vector<std::pair<Runner*, std::string>> runners;
    if (in_curr_event.runner_batter) {
        runners.push_back({&in_curr_event.runner_batter.value(), "Batter"});
    }
    if (in_curr_event.runner_1) {
        runners.push_back({&in_curr_event.runner_1.value(), "1B"});
    }
    if (in_curr_event.runner_2) {
        runners.push_back({&in_curr_event.runner_2.value(), "2B"});
    }
    if (in_curr_event.runner_3) {
        runners.push_back({&in_curr_event.runner_3.value(), "3B"});
    }

    for (auto runner = runners.begin(); runner != runners.end(); runner++){
        Runner* runner_info = runner->first;
        std::string& label = runner->second;

        json_stream << "  \"Runner " << label << "\": {\n";
        json_stream << "    \"Runner Roster Loc\": "   << std::to_string(runner_info->roster_loc) << ",\n";
        json_stream << "    \"Runner Char Id\": "      << decode("Character", runner_info->char_id, inDecode) << ",\n";
        json_stream << "    \"Runner Initial Base\": " << std::to_string(runner_info->initial_base) << ",\n";
        json_stream << "    \"Out Type\": "            << decode("Out", runner_info->out_type, inDecode) << ",\n";
        json_stream << "    \"Out Location\": "        << std::to_string(runner_info->out_location) << ",\n";
        //json_stream << "    \"Runner Basepath Location\": "  << std::to_string(runner_info->basepath_location) << ",\n";
        json_stream << "    \"Steal\": "               << decode("Steal", runner_info->steal, inDecode) << ",\n";
        json_stream << "    \"Runner Result Base\": "  << std::to_string(runner_info->result_base) << "\n";
        std::string comma = (std::next(runner) == runners.end() && !in_prev_event.has_value() ) ? "" : ",";
        json_stream << "  }" << comma << "\n";
    }

    //Previous Event - return if first event of game. Else write the event
    if (!in_prev_event.has_value()){
        json_stream << "}";
        return json_stream.str();
    }

    //=== Pitch ===

    json_stream << "  \"Previous Event\": {\n";
    json_stream << "    \"RBI\": "                     << std::to_string(in_prev_event->rbi) << ",\n";
    json_stream << "    \"Dead Ball Reason\": "        << decode("DeadBallReason", in_prev_event->dead_ball_reason, inDecode) << ",\n";
    std::string comma = (in_prev_event->pitch.has_value()) ? "," : "";
    json_stream << "    \"Result of AB\": "            << decode("AtBatResult", in_prev_event->result_of_atbat, inDecode) << comma << "\n";
    if (in_prev_event->pitch.has_value()){
        Pitch* pitch = &in_prev_event->pitch.value();
        json_stream << "    \"Pitch\": {\n";
        json_stream << "      \"Pitcher Team Id\": "    << std::to_string(pitch->pitcher_team_id) << ",\n";
        json_stream << "      \"Pitcher Char Id\": "    << decode("Character", pitch->pitcher_char_id, inDecode) << ",\n";
        json_stream << "      \"Pitch Type\": "         << decode("Pitch", pitch->pitch_type, inDecode) << ",\n";
        json_stream << "      \"Charge Type\": "        << decode("ChargePitch", pitch->charge_type, inDecode) << ",\n";
        json_stream << "      \"Star Pitch\": "         << std::to_string(pitch->star_pitch) << ",\n";
        json_stream << "      \"Pitch Speed\": "        << std::to_string(pitch->pitch_speed) << ",\n";
        json_stream << "      \"Ball Position - Strikezone\": "   << floatConverter(pitch->ball_z_strike_vs_ball) << ",\n";
        json_stream << "      \"In Strikezone\": "      << std::to_string(pitch->ball_in_strikezone) << ",\n";
        json_stream << "        \"" << pitch->bat_contact_x_pos.name << "\": " << floatConverter(pitch->bat_contact_x_pos.get_value()) << ",\n";
        json_stream << "        \"" << pitch->bat_contact_z_pos.name << "\": " << floatConverter(pitch->bat_contact_z_pos.get_value()) << ",\n";
        json_stream << "      \"DB\": "                 << std::to_string(pitch->db) << ",\n";
        json_stream << "      \"Type of Swing\": "      << decode("Swing", pitch->type_of_swing, inDecode);
        
        //=== Contact ===
        if (pitch->contact.has_value() && pitch->contact->type_of_contact.get_value() != 0xFF){
            json_stream << ",\n";

            Contact* contact = &pitch->contact.value();
            json_stream << "      \"Contact\": {\n";
            json_stream << "        \"" << contact->type_of_contact.name << "\":" << decode("Contact", contact->type_of_contact.get_value(), inDecode) << ",\n";
            json_stream << "        \"" << contact->charge_power_up.name << "\": " << floatConverter(contact->charge_power_up.get_value()) << ",\n";
            json_stream << "        \"" << contact->charge_power_down.name << "\": " << floatConverter(contact->charge_power_down.get_value()) << ",\n";
            json_stream << "        \"" << contact->moon_shot.name << "\": " << decode("MoonShot", contact->moon_shot.get_value(), inDecode) << ",\n";
            json_stream << "        \"" << contact->input_direction_push_pull.name << "\": " << decode("Stick", contact->input_direction_push_pull.get_value(), inDecode) << ",\n";
            json_stream << "        \"" << contact->input_direction_stick.name << "\": " << decode("StickVec", contact->input_direction_stick.get_value(), inDecode) << ",\n";
            json_stream << "        \"" << contact->frame_of_swing.name << "\": \"" << std::dec << contact->frame_of_swing.get_value() << "\",\n";
            json_stream << "        \"" << contact->power.name << "\": \"" << std::dec << contact->power.get_value() <<"\",\n";
            json_stream << "        \"" << contact->vert_angle.name << "\": \"" << std::dec << contact->vert_angle.get_value() << "\",\n";
            json_stream << "        \"" << contact->horiz_angle.name << "\": \"" << std::dec << contact->horiz_angle.get_value() << "\",\n";
            json_stream << "        \"" << contact->contact_absolute.name << "\": " << floatConverter(contact->contact_absolute.get_value()) << ",\n";
            json_stream << "        \"" << contact->contact_quality.name << "\": " << floatConverter(contact->contact_quality.get_value()) << ",\n";
            json_stream << "        \"" << contact->rng1.name << "\": \"" << std::dec << contact->rng1.get_value() << "\",\n";
            json_stream << "        \"" << contact->rng2.name << "\": \"" << std::dec << contact->rng2.get_value() << "\",\n";
            json_stream << "        \"" << contact->rng3.name << "\": \"" << std::dec << contact->rng3.get_value() << "\",\n";
            json_stream << "        \"" << contact->ball_x_velo.name << "\": " << floatConverter(contact->ball_x_velo.get_value()) << ",\n";
            json_stream << "        \"" << contact->ball_y_velo.name << "\": " << floatConverter(contact->ball_y_velo.get_value()) << ",\n";
            json_stream << "        \"" << contact->ball_z_velo.name << "\": " << floatConverter(contact->ball_z_velo.get_value()) << ",\n";
            json_stream << "        \"" << contact->ball_contact_x_pos.name << "\": " << floatConverter(contact->ball_contact_x_pos.get_value()) << ",\n";
            json_stream << "        \"" << contact->ball_contact_z_pos.name << "\": " << floatConverter(contact->ball_contact_z_pos.get_value()) << ",\n";
            json_stream << "        \"" << contact->ball_x_pos.name << "\": " << floatConverter(contact->ball_x_pos.get_value()) << ",\n";
            json_stream << "        \"" << contact->ball_y_pos.name << "\": " << floatConverter(contact->ball_y_pos.get_value()) << ",\n";
            json_stream << "        \"" << contact->ball_z_pos.name << "\": " << floatConverter(contact->ball_z_pos.get_value()) << ",\n";
            json_stream << "        \"" << contact->ball_hang_time.name << "\": " << std::dec << contact->ball_hang_time.get_value() << ",\n";
            json_stream << "        \"" << contact->ball_max_height.name << "\": " << floatConverter(contact->ball_max_height.get_value()) << ",\n";
            json_stream << "        \"Contact Result - Primary\": "         << decode("PrimaryContactResult", contact->primary_contact_result, inDecode) << ",\n";
            json_stream << "        \"Contact Result - Secondary\": "       << decode("SecondaryContactResult", contact->secondary_contact_result, inDecode);

            //=== Fielder ===
            //TODO could be reworked
            if (contact->first_fielder.has_value() || contact->collect_fielder.has_value()){
                json_stream << ",\n";

                //First fielder to touch the ball
                Fielder* fielder;

                //If the fielder bobbled but the same fielder collected the ball OR there was no bobble, log single fielder
                
                if (contact->first_fielder.has_value()) { fielder = &contact->first_fielder.value(); }
                else {fielder = &contact->collect_fielder.value();}

                json_stream << "        \"First Fielder\": {\n";
                json_stream << "          \"Fielder Roster Location\": " << std::to_string(fielder->fielder_roster_loc) << ",\n";
                json_stream << "          \"Fielder Position\": "        << decode("Position", fielder->fielder_pos, inDecode) << ",\n";
                json_stream << "          \"Fielder Character\": "       << decode("Character", fielder->fielder_char_id, inDecode) << ",\n";
                json_stream << "          \"Fielder Action\": "          << decode("Action", fielder->fielder_action, inDecode) << ",\n";
                json_stream << "          \"Fielder Jump\": "            << std::to_string(fielder->fielder_jump) << ",\n";
                json_stream << "          \"Fielder Swap\": "            << std::to_string(fielder->fielder_swapped_for_batter) << ",\n";
                json_stream << "          \"Fielder Manual Selected\": " << decode("ManualSelect", fielder->fielder_manual_select_arg, inDecode) << ",\n";
                json_stream << "          \"Fielder Position - X\": "    << floatConverter(fielder->fielder_x_pos) << ",\n";
                json_stream << "          \"Fielder Position - Y\": "    << floatConverter(fielder->fielder_y_pos) << ",\n";
                json_stream << "          \"Fielder Position - Z\": "    << floatConverter(fielder->fielder_z_pos) << ",\n";
                json_stream << "          \"Fielder Bobble\": "          << decode("Bobble", fielder->bobble, inDecode) << "\n";
                json_stream << "        }\n";
            }
            else{ //Finish contact section
                json_stream << "\n";
            }
            json_stream << "      }\n"; //close contact
        }
        else { //Finish pitch section
            json_stream << "\n";
        }
        json_stream << "    }\n"; //Close pitch
    }
    json_stream << "  }\n"; //Close Previous Event
    json_stream << "}";
    return json_stream.str();
}

//Scans player for possession
std::optional<StatTracker::Fielder> StatTracker::logFielderWithBall(const Core::CPUThreadGuard& guard) {
    std::optional<Fielder> fielder;
    for (u8 pos=0; pos < cRosterSize; ++pos){
        u32 aFielderControlStatus = aFielder_ControlStatus + (pos * cFielder_Offset);
        u32 aFielderPosX = aFielder_Pos_X + (pos * cFielder_Offset);
        u32 aFielderPosY = aFielder_Pos_Y + (pos * cFielder_Offset);
        u32 aFielderPosZ = aFielder_Pos_Z + (pos * cFielder_Offset);

        u32 aFielderJump = aFielder_AnyJump + (pos * cFielder_Offset);
        u32 aFielderAction = aFielder_Action + (pos * cFielder_Offset);

        u32 aFielderRosterLoc = aFielder_RosterLoc + (pos * cFielder_Offset);
        u32 aFielderCharId = aFielder_CharId + (pos * cFielder_Offset);

        bool fielder_has_ball = (PowerPC::MMU::HostRead_U8(guard, aFielderControlStatus) == 0xA);

        if (fielder_has_ball) {
            Fielder fielder_with_ball;
            //get char id
            fielder_with_ball.fielder_roster_loc = PowerPC::MMU::HostRead_U8(guard, aFielderRosterLoc);
            fielder_with_ball.fielder_char_id = PowerPC::MMU::HostRead_U8(guard, aFielderCharId);
            fielder_with_ball.fielder_pos = pos;

            fielder_with_ball.fielder_x_pos = PowerPC::MMU::HostRead_U32(guard, aFielderPosX);
            fielder_with_ball.fielder_y_pos = PowerPC::MMU::HostRead_U32(guard, aFielderPosY);
            fielder_with_ball.fielder_z_pos = PowerPC::MMU::HostRead_U32(guard, aFielderPosZ);

            if (PowerPC::MMU::HostRead_U8(guard, aFielderAction)) {
                fielder_with_ball.fielder_action = PowerPC::MMU::HostRead_U8(guard, aFielderAction); //2 = Slide, 3 = Walljump
            }
            if (PowerPC::MMU::HostRead_U8(guard, aFielderJump)) {
                fielder_with_ball.fielder_jump = PowerPC::MMU::HostRead_U8(guard, aFielderJump); //1 = jump
            }

            fielder_with_ball.fielder_manual_select_arg = PowerPC::MMU::HostRead_U8(guard, aFielder_ManualSelectArg);

            std::cout << "Fielder Pos=" << std::to_string(pos) << " Fielder RosterLoc=" << std::to_string(fielder_with_ball.fielder_roster_loc)
                      << " Fielder Action: " << std::to_string(fielder_with_ball.fielder_action)
                      << " Manual Select=" << std::to_string(fielder_with_ball.fielder_manual_select_arg)
                      << " Jump=" << std::to_string(fielder_with_ball.fielder_jump) << "\n";

            std::cout << "Logging Fielder\n";
            fielder = std::make_optional(fielder_with_ball);
            return fielder;
        }
    }
    return std::nullopt;
}

std::optional<StatTracker::Fielder> StatTracker::logFielderBobble(const Core::CPUThreadGuard& guard) {
    std::optional<Fielder> fielder;
    for (u8 pos=0; pos < cRosterSize; ++pos){
        u32 aFielderBobbleStatus = aFielder_Bobble + (pos * cFielder_Offset);
        u32 aFielderKnockoutStatus = aFielder_Knockout + (pos * cFielder_Offset);

        u32 aFielderJump = aFielder_AnyJump + (pos * cFielder_Offset);
        u32 aFielderAction = aFielder_Action + (pos * cFielder_Offset);

        u32 aFielderPosX = aFielder_Pos_X + (pos * cFielder_Offset);
        u32 aFielderPosY = aFielder_Pos_Y + (pos * cFielder_Offset);
        u32 aFielderPosZ = aFielder_Pos_Z + (pos * cFielder_Offset);

        u32 aFielderRosterLoc = aFielder_RosterLoc + (pos * cFielder_Offset);
        u32 aFielderCharId = aFielder_CharId + (pos * cFielder_Offset);
        
        u8 typeOfFielderDisruption = 0x0;
        u8 bobble_addr = PowerPC::MMU::HostRead_U8(guard, aFielderBobbleStatus);
        u8 knockout_addr = PowerPC::MMU::HostRead_U8(guard, aFielderKnockoutStatus);

        if (knockout_addr) {
            typeOfFielderDisruption = 0x10; //Knockout - no bobble
        }
        else if (bobble_addr){
            typeOfFielderDisruption = bobble_addr; //Different types of bobbles
        }

        if (typeOfFielderDisruption > 0x1) {
            Fielder fielder_that_bobbled;
            //get char id
            fielder_that_bobbled.fielder_roster_loc = PowerPC::MMU::HostRead_U8(guard, aFielderRosterLoc);
            fielder_that_bobbled.fielder_char_id = PowerPC::MMU::HostRead_U8(guard, aFielderCharId);

            fielder_that_bobbled.fielder_x_pos = PowerPC::MMU::HostRead_U32(guard, aFielderPosX);
            fielder_that_bobbled.fielder_y_pos = PowerPC::MMU::HostRead_U32(guard, aFielderPosY);
            fielder_that_bobbled.fielder_z_pos = PowerPC::MMU::HostRead_U32(guard, aFielderPosZ);
            fielder_that_bobbled.fielder_pos = pos;
            fielder_that_bobbled.bobble = typeOfFielderDisruption;

            if (PowerPC::MMU::HostRead_U8(guard, aFielderAction)) {
                fielder_that_bobbled.fielder_action = PowerPC::MMU::HostRead_U8(guard, aFielderAction); //2 = Slide, 3 = Walljump
            }
            if (PowerPC::MMU::HostRead_U8(guard, aFielderJump)) {
                fielder_that_bobbled.fielder_jump = PowerPC::MMU::HostRead_U8(guard, aFielderJump); //1 = jump
            }

            //We can read manual select now because we don't have the ball
            fielder_that_bobbled.fielder_manual_select_arg = PowerPC::MMU::HostRead_U8(guard, aFielder_ManualSelectArg);

            std::cout << "Fielder Pos=" << std::to_string(pos) << " Fielder RosterLoc=" << std::to_string(fielder_that_bobbled.fielder_roster_loc)
                      << " Fielder Action: " << std::to_string(fielder_that_bobbled.fielder_action) 
                      << " Jump=" << std::to_string(fielder_that_bobbled.fielder_jump)
                      << " Manual Select=" << std::to_string(fielder_that_bobbled.fielder_manual_select_arg)
                      << " Bobble=" << std::to_string(fielder_that_bobbled.bobble) << "\n";
                      
            fielder = std::make_optional(fielder_that_bobbled);
            return fielder;
        }
    }
    return std::nullopt;
}

//Read players from ini file and assign to team
void StatTracker::readPlayerNames(bool local_game) {
  int team0_port = m_game_info.team0_port;
  int team1_port = m_game_info.team1_port;

  if (local_game)
  {
    // Player 1
    if (team0_port == 0)
        m_game_info.team0_player = LocalPlayers::m_local_player_1;
    else {
        m_game_info.team0_player = LocalPlayers::LocalPlayers::Player();
        m_game_info.team0_player.username = "CPU";
        m_game_info.team0_player.userid = "CPU";
    }

    // other player
    if (team1_port == 1)
        m_game_info.team1_player = LocalPlayers::m_local_player_2;
    else if (team1_port == 2)
        m_game_info.team1_player = LocalPlayers::m_local_player_3;
    else if (team1_port == 3)
        m_game_info.team1_player = LocalPlayers::m_local_player_4;
    else { // 4/5 are CPUs
        m_game_info.team1_player = LocalPlayers::LocalPlayers::Player();
        m_game_info.team1_player.username = "CPU";
        m_game_info.team1_player.userid = "CPU";
    }
  }

  else
  {
    m_game_info.team0_player = m_game_info.NetplayerUserInfo[team0_port + 1];
    m_game_info.team1_player = m_game_info.NetplayerUserInfo[team1_port + 1];
  }
}


void StatTracker::setTagSetId(Tag::TagSet tag_set, bool netplay) {
    std::cout << "TagSet Id=" << tag_set.id << "," << "TagSet Name=" << tag_set.name << "\n";
    netplay ? m_state.tag_set_id_netplay = tag_set.id : m_state.tag_set_id_local = tag_set.id;
}

void StatTracker::clearTagSetId(bool netplay) {
    std::cout << "Clearing TagSet" << "\n";
    netplay ? m_state.tag_set_id_netplay = std::nullopt : m_state.tag_set_id_local = std::nullopt;
}


bool StatTracker::shouldSubmitGame() {
    bool cpuInGame = (m_game_info.getAwayTeamPlayer().GetUserID() == "CPU") || (m_game_info.getHomeTeamPlayer().GetUserID() == "CPU");
    bool tag_set_game = m_game_info.tag_set_id.has_value();
    std::cout << "Checking game submission. TagSetSelected=" << tag_set_game << " cpuInGame=" << cpuInGame << "\n";

    return (!cpuInGame && tag_set_game);
}

void StatTracker::setNetplaySession(bool netplay_session, std::string opponent_name){
    m_state.m_netplay_session = netplay_session;
    m_state.m_netplay_opponent_alias = opponent_name;
}

void StatTracker::setAvgPing(int avgPing)
{
  //std::cout << "Avg Ping=" << avgPing << "\n";
  m_game_info.avg_ping = avgPing;
}

void StatTracker::setLagSpikes(int nLagSpikes)
{
  //std::cout << "Number of Lag Spikes=" << nLagSpikes << "\n";
  m_game_info.lag_spikes = nLagSpikes;
}
void StatTracker::setNetplayerUserInfo(std::map<int, LocalPlayers::LocalPlayers::Player> userInfo)
{
  for (auto player : userInfo)
    m_game_info.NetplayerUserInfo[player.first] = player.second;
}

void StatTracker::setNetplayGameID(u64 gameID)
{
  m_pending_netplay_game_id = gameID;
}

// The server parses GameID as hex. fmt skips the digit grouping a stream's locale would add
std::string StatTracker::gameIDToHex(u64 game_id)
{
  return fmt::format("{:x}", game_id);
}

// A random id for the game that just started. On netplay the host's id is used by everyone: the
// host sends its own, and a client takes the host's if it has arrived already, or uses a
// placeholder that applyPendingNetplayGameID() replaces when it does
u64 StatTracker::generateGameID()
{
  if (m_state.m_netplay_session && !NetPlay::NetPlayClient::sIsHost())
  {
    const u64 host_id = m_pending_netplay_game_id.exchange(0);
    if (host_id != 0)
      return host_id;
  }

  u64 id = 0;
  while (id == 0)
    id = Common::Random::GenerateValue<u64>() & 0xFFFFFFFFFFFFF; // 52 bits: fits the server's BIGINT and stays exact in JavaScript

  if (m_state.m_netplay_session && NetPlay::NetPlayClient::sIsHost())
    NetPlay::NetPlayClient::SendGameID(id);

  return id;
}

void StatTracker::applyPendingNetplayGameID()
{
  const u64 host_id = m_pending_netplay_game_id.exchange(0);
  if (host_id != 0 && host_id != m_game_info.game_id)
  {
    std::cout << "GameID " << gameIDToHex(m_game_info.game_id) << " replaced by host's " << gameIDToHex(host_id) << "\n";
    m_game_info.game_id = host_id;
  }
}

// The game is leaving the match before it finished: the player quit from the pause menu.
// The exit fade starts about 50 frames after the quit is confirmed and the match data is still
// intact until the game rel is unloaded about 50 frames later, so the quit is logged in between
bool StatTracker::hasLeftGame(const Core::CPUThreadGuard& guard)
{
  return static_cast<Core::RelNumber>(PowerPC::MMU::HostRead_U16(guard, aLoadedRel)) != Core::RelNumber::InGame ||
         PowerPC::MMU::HostRead_U8(guard, aFramesExitingToMenu) != 0;
}

void StatTracker::initPlayerInfo(const Core::CPUThreadGuard& guard){
    //Read start time
    std::time_t unix_time = std::time(nullptr);
    m_game_info.start_unix_date_time = std::to_string(unix_time);
    m_game_info.start_local_date_time = std::asctime(std::localtime(&unix_time));
    m_game_info.start_local_date_time.pop_back();

    m_game_info.first_batting_team = PowerPC::MMU::HostRead_U8(guard, aFirstBattingTeam);
    m_game_info.star_skills_on     = PowerPC::MMU::HostRead_U8(guard, aStarSkillsOn);
    m_game_info.mercy_on           = PowerPC::MMU::HostRead_U8(guard, aMercyOn);
    m_game_info.away_logo         = PowerPC::MMU::HostRead_U32(guard, aAway_Logo);
    m_game_info.home_logo         = PowerPC::MMU::HostRead_U32(guard, aHome_Logo);

    //Collect port info for players
    if (m_game_info.team0_port == 0xFF && m_game_info.team1_port == 0xFF){
        //From Roeming
        std::array<u8, 2> ports = {PowerPC::MMU::HostRead_U8(guard, aPlayer1Port), PowerPC::MMU::HostRead_U8(guard, aPlayer2Port)};
        
        u8 BattingPort = ports[PowerPC::MMU::HostRead_U32(guard, aBattingTeam_P1P2)];
        u8 FieldingPort = ports[PowerPC::MMU::HostRead_U32(guard, aFieldingTeam_P1P2)];
        
        m_game_info.team0_port = ports[0];
        m_game_info.team1_port = ports[1];

        //Need to acount for possibility to init during the bottom of the inning if the fast load mod is on.
        //Read half_inning from live memory here: initPlayerInfo runs before logEventState populates
        //the current event's half_inning, so the event field is still stale (default 0) at this point.
        //BattingPort/FieldingPort above are live reads, so half_inning must be too or away/home flip.
        u8 half_inning = PowerPC::MMU::HostRead_U8(guard, aAB_HalfInning);
        if (half_inning == 0)
        {
            m_game_info.home_port = FieldingPort;
            m_game_info.away_port = BattingPort;
        }
        else
        {
            m_game_info.home_port = BattingPort;
            m_game_info.away_port = FieldingPort;
        }

        readPlayerNames(!m_game_info.netplay);

        std::string away_player_name;
        std::string home_player_name;
        if (m_game_info.away_port == m_game_info.team0_port) {
            away_player_name = m_game_info.team0_player.GetUsername();
            home_player_name = m_game_info.team1_player.GetUsername();
        }
        else{
            away_player_name = m_game_info.team1_player.GetUsername();
            home_player_name = m_game_info.team0_player.GetUsername();
        }

        std::cout << "ports[0]=" << std::to_string(PowerPC::MMU::HostRead_U8(guard, aPlayer1Port)) << " ports[1]=" << std::to_string(PowerPC::MMU::HostRead_U8(guard, aPlayer2Port)) << "\n";
        std::cout << "BattingPort=" << std::to_string(PowerPC::MMU::HostRead_U32(guard, aBattingTeam_P1P2)) << " FieldingPort=" << std::to_string(PowerPC::MMU::HostRead_U32(guard, aFieldingTeam_P1P2)) << "\n";

        std::cout << "Info:  Fielder Port=" << std::to_string(FieldingPort) << ", Batter Port=" << std::to_string(BattingPort) << "\n";
        std::cout << "Info:  Team0 Port=" << std::to_string(m_game_info.team0_port) << ", Team1 Port=" << std::to_string(m_game_info.team1_port) << "\n";
        std::cout << "Info:  Away Port=" << std::to_string(m_game_info.away_port) << ", Home Port=" << std::to_string(m_game_info.home_port) << "\n";
        std::cout << "Info:  Away Player=" << (away_player_name) << ", Home Player=" << (home_player_name) << "\n";

        initCaptains(guard);
    }
}

void StatTracker::initCaptains(const Core::CPUThreadGuard& guard)
{
    m_game_info.team0_captain_roster_loc = PowerPC::MMU::HostRead_U8(guard, aTeam0_Captain_Roster_Loc);
    m_game_info.team1_captain_roster_loc = PowerPC::MMU::HostRead_U8(guard, aTeam1_Captain_Roster_Loc);

    u8 away_captain_roster_loc = (m_game_info.away_port == m_game_info.team0_port) ? m_game_info.team0_captain_roster_loc : m_game_info.team1_captain_roster_loc;
    u8 home_captain_roster_loc = (m_game_info.home_port == m_game_info.team0_port) ? m_game_info.team0_captain_roster_loc : m_game_info.team1_captain_roster_loc;

    std::cout << "Info:  Team0 Captain=" << std::to_string(m_game_info.team0_captain_roster_loc) << ", Home Captain=" << (std::to_string(m_game_info.team1_captain_roster_loc)) << "\n";
    std::cout << "Info:  Away Captain=" << std::to_string(away_captain_roster_loc) << ", Home Captain=" << (std::to_string(home_captain_roster_loc)) << "\n\n";
}

void StatTracker::onGameQuit(const Core::CPUThreadGuard& guard){
    // only the team that opened the pause menu can quit from it. the owner isn't cleared when
    // the menu closes, so it only counts while the game is paused. the pause data is part of the
    // game rel, so it can't be read if the rel is already gone, e.g. after a reset
    if (static_cast<Core::RelNumber>(PowerPC::MMU::HostRead_U16(guard, aLoadedRel)) == Core::RelNumber::InGame &&
        PowerPC::MMU::HostRead_U8(guard, aIsPaused) != 0)
    {
        const u32 quitter_team = PowerPC::MMU::HostRead_U32(guard, aPauseOwnerTeam);
        if (quitter_team <= 1)
        {
            const u8 quitter_port = PowerPC::MMU::HostRead_U8(guard, quitter_team == 0 ? aPlayer1Port : aPlayer2Port);
            m_game_info.quitter_team = (quitter_port == m_game_info.away_port);
        }
    }
    logGameInfo(guard);

    //Remove current event, wasn't finished
    auto it = m_game_info.events.find(m_game_info.event_num);
    if (it != m_game_info.events.end())
    {
        m_game_info.events.erase(it);
    }

    std::cout << "Quit detected\n";

    //Write the quit files here. The caller then sets GAME_OVER, so the INGAME case of the game
    //state machine writes the normal stat files and submits the game like a finished one.
    std::string jsonPath = getStatJsonPath("quit.decode.");
    std::string json = getStatJSON(true);
    
    File::WriteStringToFile(jsonPath, json);

    jsonPath = getStatJsonPath("quit.");
    json = getStatJSON(false, true);
    
    File::WriteStringToFile(jsonPath, json);
}

std::optional<StatTracker::Runner> StatTracker::logRunnerInfo(const Core::CPUThreadGuard& guard, u8 base){
    std::optional<Runner> runner;
    //See if there is a runner in this pos
    if (PowerPC::MMU::HostRead_U8(guard, aRunner_RosterLoc + (base * cRunner_Offset)) != 0xFF){
        Runner init_runner;
        init_runner.roster_loc = PowerPC::MMU::HostRead_U8(guard, aRunner_RosterLoc + (base * cRunner_Offset));
        init_runner.char_id = PowerPC::MMU::HostRead_U8(guard, aRunner_CharId + (base * cRunner_Offset));
        init_runner.initial_base = base;
        init_runner.basepath_location = PowerPC::MMU::HostRead_U32(guard, aRunner_BasepathPercentage + (base * cRunner_Offset));
        runner = std::make_optional(init_runner);
        return runner;        
    }
    return runner;
}

bool StatTracker::anyRunnerStealing(const Core::CPUThreadGuard& guard, Event& in_event)
{
    u8 runner_1_stealing = PowerPC::MMU::HostRead_U8(guard, aRunner_Stealing + (1 * cRunner_Offset));
    u8 runner_2_stealing = PowerPC::MMU::HostRead_U8(guard, aRunner_Stealing + (2 * cRunner_Offset));
    u8 runner_3_stealing = PowerPC::MMU::HostRead_U8(guard, aRunner_Stealing + (3 * cRunner_Offset));

    return (runner_1_stealing || runner_2_stealing || runner_3_stealing);
}

void StatTracker::logRunnerEvents(const Core::CPUThreadGuard& guard, Runner* in_runner){
    //Return if no runner
    if (in_runner->out_type != static_cast<u8>(OUT_TYPE::NONE) ) { return; }

    //Return if runner has already gotten out, or the ball is dead due to HR, GRD, or Ball Dead.
    in_runner->out_type = PowerPC::MMU::HostRead_U8(guard, aRunner_OutType + (in_runner->initial_base * cRunner_Offset));
    u8 dead_ball_reason = PowerPC::MMU::HostRead_U8(guard, aAB_DeadBallReason);
    if (in_runner->out_type != static_cast<u8>(OUT_TYPE::NONE)) {
        in_runner->out_location = PowerPC::MMU::HostRead_U8(guard, aRunner_CurrentBase + (in_runner->initial_base * cRunner_Offset));
        in_runner->result_base = 0xFF;
        in_runner->basepath_location = PowerPC::MMU::HostRead_U32(guard, aRunner_BasepathPercentage + (in_runner->initial_base * cRunner_Offset));

        std::cout << "Logging Runner " << std::to_string(in_runner->initial_base) << ": Out. Type=" << std::to_string(in_runner->out_type)
        << " Location=" << std::to_string(in_runner->out_location) << "\n";
    }
    else if (dead_ball_reason == static_cast<u8>(DEAD_BALL_REASON::HOME_RUN))
        in_runner->result_base = 4;
    else if (dead_ball_reason == static_cast<u8>(DEAD_BALL_REASON::GROUND_RULE_DOUBLE))
        in_runner->result_base = std::min<u8>(in_runner->initial_base + 2, 4);
    else if (dead_ball_reason == static_cast<u8>(DEAD_BALL_REASON::BALL_DEAD))
        // techincally, ball dead is "base reached at time of the throw" + 2 bases.
        // For simplicity, we are assuming the current base == base reached at time of throw, since they should be very similar.
        in_runner->result_base = std::min<u8>(PowerPC::MMU::HostRead_U8(guard, aRunner_CurrentBase + (in_runner->initial_base * cRunner_Offset)) + 2, 4);
    else {
        in_runner->result_base = PowerPC::MMU::HostRead_U8(guard, aRunner_CurrentBase + (in_runner->initial_base * cRunner_Offset));
        //A runner standing on home plate reads as base 0 until the game counts the run, which makes it 4.
        //If the run never counts (a foul, a caught fly, strike three) the runner goes back to their base
        if (in_runner->result_base == 0 && in_runner->initial_base != 0){
            in_runner->result_base = in_runner->initial_base;
        }
        //When the third out is a force, a runner who touched home first still reads 4, but the game
        //credits no run on the play (running_recordOut sets the flag, processScoreChanges returns),
        //so the runner goes back to their base. Rio Web counts a play's runs from base 4.
        if (in_runner->result_base == 4 && in_runner->initial_base != 0 &&
            PowerPC::MMU::HostRead_U8(guard, aAB_ForcedOutToEndInning) != 0){
            in_runner->result_base = in_runner->initial_base;
        }
    }

    if (PowerPC::MMU::HostRead_U8(guard, aRunner_Stealing + (in_runner->initial_base * cRunner_Offset)) > in_runner->steal){
        in_runner->steal = PowerPC::MMU::HostRead_U8(guard, aRunner_Stealing + (in_runner->initial_base * cRunner_Offset));
        std::cout << "Logging Runner " << std::to_string(in_runner->initial_base) << ": Steal. Type=" << std::to_string(in_runner->steal)<< "\n";
    }
}

std::string StatTracker::decode(std::string type, u8 value, bool decode){
    if (!decode) { return std::to_string(value);}

    std::string retVal = "Unable to Decode";
    
    if (type == "Character"){
        if (cCharIdToCharName.count(value)){
            retVal = cCharIdToCharName.at(value);
        }
    }
    else if (type == "Stadium"){
        if (cStadiumIdToStadiumName.count(value)){
            retVal = cStadiumIdToStadiumName.at(value);
        }
    }
    else if (type == "Logo"){
        if (cLogoIdToTeamName.count(value)){
            retVal = cLogoIdToTeamName.at(value);
        }
    }
    else if (type == "Contact"){
        if (cTypeOfContactToHR.count(value)){
            retVal = cTypeOfContactToHR.at(value);
        }
    }
    else if (type == "Hand"){
        if (cHandToHR.count(value)){
            retVal = cHandToHR.at(value);
        }
    }
    else if (type == "Stick"){
        if (cInputDirectionToHR.count(value)){
            retVal = cInputDirectionToHR.at(value);
        }
    }
    else if (type == "StickVec"){
        retVal = "";
        if ( (value & 0x1) > 0 ){
            if (retVal != ""){
                retVal += "+";
            }
            retVal += "Left";
        }
        if ( (value & 0x2) > 0 ){
            if (retVal != ""){
                retVal += "+";
            }
            retVal += "Right";
        } 
        if ( (value & 0x4) > 0 ){
            if (retVal != ""){
                retVal += "+";
            }
            retVal += "Down";
        } 
        if ( (value & 0x8) > 0 ){
            if (retVal != ""){
                retVal += "+";
            }
            retVal += "Up";
        } 
    }
    else if (type == "Pitch"){
        if (cPitchTypeToHR.count(value)){
            retVal = cPitchTypeToHR.at(value);
        }
    }
    else if (type == "ChargePitch"){
        if (cChargePitchTypeToHR.count(value)){
            retVal = cChargePitchTypeToHR.at(value);
        }
    }
    else if (type == "Swing"){
        if (cTypeOfSwing.count(value)){
            retVal = cTypeOfSwing.at(value);
        }
    }
    else if (type == "MoonShot"){
        if (cMoonShotStatus.count(value)){
            retVal = cMoonShotStatus.at(value);
        }
    }
    else if (type == "Position"){
        if (cPosition.count(value)){
            retVal = cPosition.at(value);
        }
    }
    else if (type == "Action"){
        if (cFielderActions.count(value)){
            retVal = cFielderActions.at(value);
        }
    }
    else if (type == "Bobble"){
        if (cFielderBobbles.count(value)){
            retVal = cFielderBobbles.at(value);
        }
    }
    else if (type == "ManualSelect"){
        if (cManualSelectDecode.count(value)){
            retVal = cManualSelectDecode.at(value);
        }
    }
    else if (type == "Steal"){
        if (cStealType.count(value)){
            retVal = cStealType.at(value);
        }
    }
    else if (type == "Out"){
        if (cOutType.count(value)){
            retVal = cOutType.at(value);
        }
    }
    else if (type == "PrimaryContactResult"){
        if (cPrimaryContactResult.count(value)){
            retVal = cPrimaryContactResult.at(value);
        }
    }
    else if (type == "SecondaryContactResult"){
        if (cSecondaryContactResult.count(value)){
            retVal = cSecondaryContactResult.at(value);
        }
    }
    else if (type == "PitchResult"){
        if (cPitchResult.count(value)){
            retVal = cPitchResult.at(value);
        }
    }
    else if (type == "AtBatResult"){
        if (cAtBatResult.count(value)){
            retVal = cAtBatResult.at(value);
        }
    }
    else if (type == "DeadBallReason"){
        if (cDeadBallReason.count(value)){
            retVal = cDeadBallReason.at(value);
        }
    }
    else if (type == "QuitterTeam"){
        if (value == 0){
            retVal = "Home";
        }
        else if (value == 1){
            retVal = "Away";
        }
        else if (value == 2){
            retVal = "Crash";
        }
        else if (value == 0xFF){
            retVal = "None";
        }
    }
    else{
        retVal += ". Invalid Type (" + type + ")";
    }
    
    if (retVal == "Unable to Decode"){
        retVal += ". Invalid Value (" + std::to_string(value) + ").";
    }
    return ("\"" + retVal + "\"");
}

void StatTracker::postOngoingGame(Event& in_curr_event){
    if (!shouldSubmitGame()){ return; }

    std::cout << "postOngoingGame()\n";

    std::stringstream json_stream;

    json_stream << "{\n";
    std::string start_date_time = m_game_info.start_unix_date_time;
    json_stream << "  \"GameID\": \"" << gameIDToHex(m_game_info.game_id) << "\",\n";
    json_stream << "  \"Date - Start\": \"" << start_date_time << "\",\n";

    std::string tag_set_id_str = "-1";
    if (m_game_info.tag_set_id.has_value()){
        tag_set_id_str = std::to_string(m_game_info.tag_set_id.value());
    }
    json_stream << "  \"TagSetID\": " << tag_set_id_str << ",\n";
    json_stream << "  \"Loaded from HUD\": " << std::to_string(m_game_info.fastResetFromHUD) << ",\n";
    json_stream << "  \"StadiumID\": " << decode("Stadium", m_game_info.stadium, false) << ",\n";
    json_stream << "  \"Away Logo\": "  << decode("Logo", m_game_info.away_logo, false) << ",\n";
    json_stream << "  \"Home Logo\": "  << decode("Logo", m_game_info.home_logo, false) << ",\n";
    json_stream << "  \"Away Player\": \""  << m_game_info.getAwayTeamPlayer().GetUserID() << "\",\n";
    json_stream << "  \"Home Player\": \""  << m_game_info.getHomeTeamPlayer().GetUserID() << "\",\n";

    u8 away_captain_roster_loc = (m_game_info.away_port == m_game_info.team0_port) ? m_game_info.team0_captain_roster_loc : m_game_info.team1_captain_roster_loc;
    u8 home_captain_roster_loc = (m_game_info.home_port == m_game_info.team0_port) ? m_game_info.team0_captain_roster_loc : m_game_info.team1_captain_roster_loc;

    json_stream << "  \"Away Captain\": " << std::to_string(away_captain_roster_loc) << ",\n";
    json_stream << "  \"Home Captain\": " << std::to_string(home_captain_roster_loc) << ",\n";

    for (int team = 0; team < 2; ++team) {
        std::string team_str = (team == 0) ? "Away" : "Home";

        json_stream << "  \"" << team_str << " CharIDs\": [";
        for (int roster = 0; roster < 9; ++roster) {
            json_stream << std::to_string(m_game_info.character_summaries[team][roster].char_id);
            if (roster < 8) json_stream << ", ";
        }
        json_stream << "],\n";

        json_stream << "  \"" << team_str << " Fielding Positions\": [";
        for (int roster = 0; roster < 9; ++roster) {
            json_stream << decode("Position", m_fielder_tracker[team].fielder_map[roster].current_pos, false);
            if (roster < 8) json_stream << ", ";
        }
        json_stream << "],\n";

        json_stream << "  \"" << team_str << " Superstars\": [";
        for (int roster = 0; roster < 9; ++roster) {
            json_stream << std::to_string(m_game_info.character_summaries[team][roster].is_starred);
            if (roster < 8) json_stream << ", ";
        }
        json_stream << "],\n";
    }

    json_stream << "  \"Inning\": "       << std::to_string(in_curr_event.inning) << ",\n";
    json_stream << "  \"Half Inning\": "  << std::to_string(in_curr_event.half_inning) << ",\n";
    json_stream << "  \"Away Score\": "   << std::dec << in_curr_event.away_score << ",\n";
    json_stream << "  \"Home Score\": "   << std::dec << in_curr_event.home_score << ",\n";
    json_stream << "  \"Away Stars\": "   << std::to_string(in_curr_event.away_stars) << ",\n";
    json_stream << "  \"Home Stars\": "   << std::to_string(in_curr_event.home_stars) << ",\n";
    json_stream << "  \"Outs\": "         << std::to_string(in_curr_event.outs) << ",\n";

    json_stream << "  \"Away Inning Scores\": [";
    for (u8 i = 0; i < in_curr_event.inning && i < 18; ++i) {
        json_stream << in_curr_event.away_inning_scores[i];
        if (i < std::min<int>(in_curr_event.inning, 18) - 1) json_stream << ", ";
    }
    json_stream << "],\n";

    u8 home_inning_limit = (in_curr_event.half_inning == 0) ? in_curr_event.inning - 1 : in_curr_event.inning;
    json_stream << "  \"Home Inning Scores\": [";
    for (u8 i = 0; i < home_inning_limit && i < 18; ++i) {
        json_stream << in_curr_event.home_inning_scores[i];
        if (i < std::min<int>(home_inning_limit, 18) - 1) json_stream << ", ";
    }
    json_stream << "],\n";

    json_stream << "  \"Innings Selected\": " << std::to_string(m_game_info.innings_selected) << ",\n";
    json_stream << "  \"Star Chance\": "      << std::to_string(in_curr_event.is_star_chance) << ",\n";
    json_stream << "  \"Chemistry Links on Base\": " << std::to_string(in_curr_event.chem_links_ob) << ",\n";
    json_stream << "  \"Pitcher Roster Loc\": "  << std::to_string(in_curr_event.pitcher_roster_loc) << ",\n";
    json_stream << "  \"Batter Roster Loc\": "   << std::to_string(in_curr_event.batter_roster_loc) << ",\n";

    int pitcher_team = (in_curr_event.half_inning == 0) ? 1 : 0;
    int batter_team  = (in_curr_event.half_inning == 0) ? 0 : 1;

    u8 batter_hand = m_game_info.character_summaries[batter_team][in_curr_event.batter_roster_loc].batting_hand;
    json_stream << "  \"Batter Hand\": " << decode("Hand", batter_hand, false) << ",\n";

    bool runner_1 = (in_curr_event.runner_1.has_value());
    bool runner_2 = (in_curr_event.runner_2.has_value());
    bool runner_3 = (in_curr_event.runner_3.has_value());
    json_stream << "  \"Runner 1B Roster\": " << (runner_1 ? std::to_string(in_curr_event.runner_1.value().roster_loc) : "-1") << ",\n";
    json_stream << "  \"Runner 2B Roster\": " << (runner_2 ? std::to_string(in_curr_event.runner_2.value().roster_loc) : "-1") << ",\n";
    json_stream << "  \"Runner 3B Roster\": " << (runner_3 ? std::to_string(in_curr_event.runner_3.value().roster_loc) : "-1") << ",\n";

    EndGameRosterDefensiveStats& p_stat = m_game_info.character_summaries[pitcher_team][in_curr_event.pitcher_roster_loc].end_game_defensive_stats;
    json_stream << "  \"Pitcher Stats\": {\n";
    json_stream << "    \"Batters Faced\": "       << std::to_string(p_stat.batters_faced) << ",\n";
    json_stream << "    \"Runs Allowed\": "        << std::dec << p_stat.runs_allowed << ",\n";
    json_stream << "    \"Earned Runs\": "         << std::dec << p_stat.earned_runs << ",\n";
    json_stream << "    \"Batters Walked\": "      << p_stat.batters_walked << ",\n";
    json_stream << "    \"Batters Hit\": "         << p_stat.batters_hit << ",\n";
    json_stream << "    \"Hits Allowed\": "        << p_stat.hits_allowed << ",\n";
    json_stream << "    \"HRs Allowed\": "         << p_stat.homeruns_allowed << ",\n";
    json_stream << "    \"Pitches Thrown\": "      << p_stat.pitches_thrown << ",\n";
    json_stream << "    \"Stamina\": "             << p_stat.stamina << ",\n";
    json_stream << "    \"Strikeouts\": "          << std::to_string(p_stat.strike_outs) << ",\n";
    json_stream << "    \"Star Pitches Thrown\": " << std::to_string(p_stat.star_pitches_thrown) << ",\n";
    json_stream << "    \"Outs Pitched\": "        << std::to_string(p_stat.outs_pitched) << "\n";
    json_stream << "  },\n";

    EndGameRosterOffensiveStats& b_stat = m_game_info.character_summaries[batter_team][in_curr_event.batter_roster_loc].end_game_offensive_stats;
    json_stream << "  \"Batter Stats\": {\n";
    json_stream << "    \"At Bats\": "          << std::to_string(b_stat.at_bats) << ",\n";
    json_stream << "    \"Hits\": "             << std::to_string(b_stat.hits) << ",\n";
    json_stream << "    \"Singles\": "          << std::to_string(b_stat.singles) << ",\n";
    json_stream << "    \"Doubles\": "          << std::to_string(b_stat.doubles) << ",\n";
    json_stream << "    \"Triples\": "          << std::to_string(b_stat.triples) << ",\n";
    json_stream << "    \"Homeruns\": "         << std::to_string(b_stat.homeruns) << ",\n";
    json_stream << "    \"Successful Bunts\": " << std::to_string(b_stat.successful_bunts) << ",\n";
    json_stream << "    \"Sac Flys\": "         << std::to_string(b_stat.sac_flys) << ",\n";
    json_stream << "    \"Strikeouts\": "       << std::to_string(b_stat.strikouts) << ",\n";
    json_stream << "    \"Walks (4 Balls)\": "  << std::to_string(b_stat.walks_4balls) << ",\n";
    json_stream << "    \"Walks (Hit)\": "      << std::to_string(b_stat.walks_hit) << ",\n";
    json_stream << "    \"RBI\": "              << std::to_string(b_stat.rbi) << ",\n";
    json_stream << "    \"Bases Stolen\": "     << std::to_string(b_stat.bases_stolen) << ",\n";
    json_stream << "    \"Star Hits\": "        << std::to_string(b_stat.star_hits) << "\n";
    json_stream << "  }\n";
    json_stream << "}\n";

    // Hand the finished payload off to the background worker so the blocking POST
    // does not stall the emulation thread. The string is passed by value, so the
    // worker never touches game state the emulation thread is still mutating.
    m_ongoing_game_submitter.QueuePost(json_stream.str());
}
void StatTracker::updateOngoingGame(Event& in_curr_event){
    if (!shouldSubmitGame()){ return; }
    
    std::stringstream json_stream;

    json_stream << "{\n";
    json_stream << "  \"GameID\": \"" << gameIDToHex(m_game_info.game_id) << "\",\n";
    json_stream << "  \"Inning\": "                  << std::to_string(in_curr_event.inning) << ",\n";
    json_stream << "  \"Half Inning\": "             << std::to_string(in_curr_event.half_inning) << ",\n";
    json_stream << "  \"Away Score\": "              << std::dec << in_curr_event.away_score << ",\n";
    json_stream << "  \"Home Score\": "              << std::dec << in_curr_event.home_score << ",\n";
    json_stream << "  \"Outs\": "                    << std::to_string(in_curr_event.outs) << ",\n";
    json_stream << "  \"Away Stars\": "              << std::to_string(in_curr_event.away_stars) << ",\n";
    json_stream << "  \"Home Stars\": "              << std::to_string(in_curr_event.home_stars) << ",\n";
    json_stream << "  \"Chemistry Links on Base\": " << std::to_string(in_curr_event.chem_links_ob) << ",\n";
    json_stream << "  \"Pitcher Roster Loc\": "      << std::to_string(in_curr_event.pitcher_roster_loc) << ",\n";
    json_stream << "  \"Batter Roster Loc\": "       << std::to_string(in_curr_event.batter_roster_loc) << ",\n";

    int batter_team_for_hand = (in_curr_event.half_inning == 0) ? 0 : 1;
    u8 batter_hand = m_game_info.character_summaries[batter_team_for_hand][in_curr_event.batter_roster_loc].batting_hand;
    json_stream << "  \"Batter Hand\": "  << decode("Hand", batter_hand, false) << ",\n";

    bool runner_1, runner_2, runner_3;
    runner_1 = (in_curr_event.runner_1.has_value());
    runner_2 = (in_curr_event.runner_2.has_value());
    runner_3 = (in_curr_event.runner_3.has_value());
    
    json_stream << "  \"Runner 1B Roster\": "   << (runner_1 ? std::to_string(in_curr_event.runner_1.value().roster_loc) : "-1") << ",\n";
    json_stream << "  \"Runner 2B Roster\": "   << (runner_2 ? std::to_string(in_curr_event.runner_2.value().roster_loc) : "-1") << ",\n";
    json_stream << "  \"Runner 3B Roster\": "   << (runner_3 ? std::to_string(in_curr_event.runner_3.value().roster_loc) : "-1") << ",\n";

    json_stream << "  \"Away Inning Scores\": [";
    for (u8 i = 0; i < in_curr_event.inning && i < 18; ++i) {
        json_stream << in_curr_event.away_inning_scores[i];
        if (i < std::min<int>(in_curr_event.inning, 18) - 1) json_stream << ", ";
    }
    json_stream << "],\n";

    u8 home_inning_limit = (in_curr_event.half_inning == 0) ? in_curr_event.inning - 1 : in_curr_event.inning;
    json_stream << "  \"Home Inning Scores\": [";
    for (u8 i = 0; i < home_inning_limit && i < 18; ++i) {
        json_stream << in_curr_event.home_inning_scores[i];
        if (i < std::min<int>(home_inning_limit, 18) - 1) json_stream << ", ";
    }
    json_stream << "],\n";

    json_stream << "  \"Star Chance\": "     << std::to_string(in_curr_event.is_star_chance) << ",\n";

    for (int team = 0; team < 2; ++team) {
        std::string team_str = (team == 0) ? "Away" : "Home";

        json_stream << "  \"" << team_str << " Fielding Positions\": [";
        for (int roster = 0; roster < 9; ++roster) {
            json_stream << decode("Position", m_fielder_tracker[team].fielder_map[roster].current_pos, false);
            if (roster < 8) json_stream << ", ";
        }
        json_stream << "],\n";
    }

    // Pitcher is on the team NOT batting: half_inning 0 = away bats, home pitches
    int pitcher_team = (in_curr_event.half_inning == 0) ? 1 : 0;
    int batter_team  = (in_curr_event.half_inning == 0) ? 0 : 1;

    EndGameRosterDefensiveStats& p_stat = m_game_info.character_summaries[pitcher_team][in_curr_event.pitcher_roster_loc].end_game_defensive_stats;
    json_stream << "  \"Pitcher Stats\": {\n";
    json_stream << "    \"Batters Faced\": "       << std::to_string(p_stat.batters_faced) << ",\n";
    json_stream << "    \"Runs Allowed\": "        << std::dec << p_stat.runs_allowed << ",\n";
    json_stream << "    \"Earned Runs\": "         << std::dec << p_stat.earned_runs << ",\n";
    json_stream << "    \"Batters Walked\": "      << p_stat.batters_walked << ",\n";
    json_stream << "    \"Batters Hit\": "         << p_stat.batters_hit << ",\n";
    json_stream << "    \"Hits Allowed\": "        << p_stat.hits_allowed << ",\n";
    json_stream << "    \"HRs Allowed\": "         << p_stat.homeruns_allowed << ",\n";
    json_stream << "    \"Pitches Thrown\": "      << p_stat.pitches_thrown << ",\n";
    json_stream << "    \"Stamina\": "             << p_stat.stamina << ",\n";
    json_stream << "    \"Strikeouts\": "          << std::to_string(p_stat.strike_outs) << ",\n";
    json_stream << "    \"Star Pitches Thrown\": " << std::to_string(p_stat.star_pitches_thrown) << ",\n";
    json_stream << "    \"Outs Pitched\": "        << std::to_string(p_stat.outs_pitched) << "\n";
    json_stream << "  },\n";

    EndGameRosterOffensiveStats& b_stat = m_game_info.character_summaries[batter_team][in_curr_event.batter_roster_loc].end_game_offensive_stats;
    json_stream << "  \"Batter Stats\": {\n";
    json_stream << "    \"At Bats\": "          << std::to_string(b_stat.at_bats) << ",\n";
    json_stream << "    \"Hits\": "             << std::to_string(b_stat.hits) << ",\n";
    json_stream << "    \"Singles\": "          << std::to_string(b_stat.singles) << ",\n";
    json_stream << "    \"Doubles\": "          << std::to_string(b_stat.doubles) << ",\n";
    json_stream << "    \"Triples\": "          << std::to_string(b_stat.triples) << ",\n";
    json_stream << "    \"Homeruns\": "         << std::to_string(b_stat.homeruns) << ",\n";
    json_stream << "    \"Successful Bunts\": " << std::to_string(b_stat.successful_bunts) << ",\n";
    json_stream << "    \"Sac Flys\": "         << std::to_string(b_stat.sac_flys) << ",\n";
    json_stream << "    \"Strikeouts\": "       << std::to_string(b_stat.strikouts) << ",\n";
    json_stream << "    \"Walks (4 Balls)\": "  << std::to_string(b_stat.walks_4balls) << ",\n";
    json_stream << "    \"Walks (Hit)\": "      << std::to_string(b_stat.walks_hit) << ",\n";
    json_stream << "    \"RBI\": "              << std::to_string(b_stat.rbi) << ",\n";
    json_stream << "    \"Bases Stolen\": "     << std::to_string(b_stat.bases_stolen) << ",\n";
    json_stream << "    \"Star Hits\": "        << std::to_string(b_stat.star_hits) << "\n";
    json_stream << "  }\n";
    json_stream << "}\n";

    // Hand the finished payload off to the background worker (see postOngoingGame).
    m_ongoing_game_submitter.QueueUpdate(json_stream.str());
}

StatTracker::OngoingGameSubmitter::~OngoingGameSubmitter()
{
    {
        std::lock_guard lg(m_lock);
        m_shutdown = true;
    }
    m_cv.notify_one();
    if (m_thread.joinable())
        m_thread.join();
}

void StatTracker::OngoingGameSubmitter::QueuePost(std::string payload)
{
    Enqueue(Item{Kind::Post, std::move(payload)});
}

void StatTracker::OngoingGameSubmitter::QueueUpdate(std::string payload)
{
    Enqueue(Item{Kind::Update, std::move(payload)});
}

void StatTracker::OngoingGameSubmitter::EnsureThreadStarted()
{
    // Lazily start the worker on first use so games that never submit (and the
    // brief windows where a StatTracker is constructed and torn down) pay nothing.
    // Caller must hold m_lock.
    if (!m_thread_started)
    {
        m_thread_started = true;
        m_thread = std::thread(&OngoingGameSubmitter::ThreadLoop, this);
    }
}

void StatTracker::OngoingGameSubmitter::Enqueue(Item&& item)
{
    std::lock_guard lg(m_lock);
    if (m_shutdown)
        return;

    // Coalesce: an update only supersedes an update that is still waiting at the
    // tail of the queue. The item the worker is currently sending has already been
    // popped, so it is never affected; a post at the tail is never overwritten or
    // reordered. This keeps a backlog from a slow request bounded to one pending
    // update while preserving post-before-update ordering.
    if (item.kind == Kind::Update && !m_items.empty() && m_items.back().kind == Kind::Update)
    {
        m_items.back().payload = std::move(item.payload);
    }
    else
    {
        m_items.push(std::move(item));
    }

    EnsureThreadStarted();
    m_cv.notify_one();
}

void StatTracker::OngoingGameSubmitter::ThreadLoop()
{
    Common::SetCurrentThreadName("RioOngoingGameQueue");

    while (true)
    {
        Item item;
        {
            std::unique_lock lg(m_lock);
            m_cv.wait(lg, [&] { return !m_items.empty() || m_shutdown; });

            // On shutdown, stop promptly: discard whatever is still queued instead of
            // draining it. A request already in flight (popped before m_shutdown was
            // set) finishes on its own, so teardown is bounded by a single request's
            // timeout rather than the whole backlog.
            if (m_shutdown)
                return;

            item = std::move(m_items.front());
            m_items.pop();
        }

        // Blocking POST happens here, off the emulation thread. m_http is owned and
        // touched only by this thread, so it is never used concurrently.
        m_http.Post(s_url, item.payload, {{"Content-Type", "application/json"}});
    }
}

bool StatTracker::hasEnoughStarsForStarSwing(const Core::CPUThreadGuard& guard, Event& in_event)
{
    u8 batter_stars = (in_event.half_inning == 0) ? in_event.away_stars : in_event.home_stars;

    u8 batter_roster_loc = in_event.batter_roster_loc;
    u8 batter_char_id = m_game_info.character_summaries[in_event.half_inning][batter_roster_loc].char_id;

    u8 captain_roster_loc = (in_event.half_inning == 0)
        ? ((m_game_info.away_port == m_game_info.team0_port) ? m_game_info.team0_captain_roster_loc : m_game_info.team1_captain_roster_loc)
        : ((m_game_info.home_port == m_game_info.team0_port) ? m_game_info.team0_captain_roster_loc : m_game_info.team1_captain_roster_loc);

    u8 star_cost;
    if (batter_roster_loc == captain_roster_loc) {
        star_cost = 1; // actual captain
    } else if (cCaptainTypeCharIds.count(batter_char_id)) {
        star_cost = 2; // captain-type but not the captain this game
    } else {
        star_cost = 1; // non-captain character
    }

    return batter_stars >= star_cost;
}