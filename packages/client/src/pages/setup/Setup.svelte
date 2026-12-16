<script lang="ts">
  import OverlayNotice from "$lib/components/OverlayNotice.svelte";
  import AudioOutputCard from "./AudioOutputCard.svelte";
  import VideoOutputCard from "./VideoOutputCard.svelte";
  import HdmiSignalCard from "./HdmiSignalCard.svelte";

  let videoOutputCard: VideoOutputCard;
</script>

<OverlayNotice message="Audio and video outputs can't be changed." />
<AudioOutputCard />
<VideoOutputCard bind:this={videoOutputCard} />
<HdmiSignalCard onchanged={() => videoOutputCard.loadSignal()} />
